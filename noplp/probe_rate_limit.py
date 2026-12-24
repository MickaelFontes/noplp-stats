"""Probe the Fandom wiki API for its sustained rate limit in requests per minute.

For each rate, requests are sent at even intervals for ``--duration`` seconds
(default 15 minutes) using distinct song titles from ``data/db_lyrics.csv``, with
a cooldown between rates. 404s are treated as missing wiki pages and skipped;
the first rate-limit or server failure stops the probe and is printed in full.

Use this script sparingly and never during a full database scrape.

Examples:
    poetry run python noplp/probe_rate_limit.py --dry-run
    poetry run python noplp/probe_rate_limit.py --rates 70,80,90 --duration 900 --cooldown 900
"""

import argparse
import asyncio
import csv
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from textwrap import indent
from typing import Any
from urllib.parse import quote

import aiohttp

from noplp.scrapers.wiki_api import (
    API_PAGE_ENDPOINT,
    is_cloudflare_response,
    parse_retry_after,
)

DEFAULT_PAGES_CSV = Path("data/db_lyrics.csv")
DEFAULT_RATES = "70,80,90,100,110"
DEFAULT_DURATION = 900.0
DEFAULT_COOLDOWN = 900.0
HEADER_PREFIXES = (
    "retry-after",
    "ratelimit",
    "x-ratelimit",
    "cf-ray",
    "cf-mitigated",
    "server",
)
COLOR = sys.stdout.isatty()
CHALLENGE_META_PATTERN = re.compile(
    r"<meta\b[^>]*http-equiv=['\"]?refresh['\"]?[^>]*>", re.IGNORECASE
)
CHALLENGE_CONTENT_PATTERN = re.compile(
    r"content=['\"]?(\d+(?:\.\d+)?)['\"]?", re.IGNORECASE
)
CF_BM_EXPIRES_PATTERN = re.compile(r"__cf_bm=.*?Expires=([^;]+)", re.IGNORECASE)


def parse_challenge_refresh(body: str) -> float | None:
    """Extract the wait hint from a Cloudflare challenge's refresh meta tag."""
    for tag in CHALLENGE_META_PATTERN.findall(body):
        if match := CHALLENGE_CONTENT_PATTERN.search(tag):
            return max(0.0, float(match.group(1)))
    return None


def parse_cookie_wait(headers: Any) -> float | None:
    """Return seconds until the Cloudflare __cf_bm bot cookie expires."""
    values = (
        headers.getall("Set-Cookie", [])
        if hasattr(headers, "getall")
        else [headers.get("Set-Cookie", "")]
    )
    for value in values:
        if match := CF_BM_EXPIRES_PATTERN.search(value):
            try:
                expires = parsedate_to_datetime(match.group(1).strip())
            except (TypeError, ValueError, IndexError):
                return None
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            return max(0.0, (expires - datetime.now(timezone.utc)).total_seconds())
    return None


def _paint(text: str, code: str) -> str:
    """Add ANSI color when stdout is a terminal."""
    return f"\033[{code}m{text}\033[0m" if COLOR else text


@dataclass
class Attempt:
    """Outcome of one probe request."""

    rpm: float
    title: str
    status: int
    latency: float
    retry_after: float | None = None
    challenge_refresh: float | None = None
    cookie_wait: float | None = None
    cloudflare: bool = False
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        """Return whether the API answered with usable wikitext."""
        return self.status == 200 and self.error is None


@dataclass
class RateSummary:
    """Aggregated outcome for one sustained rate window."""

    rpm: float
    duration: float
    elapsed: float = 0.0
    completed: bool = False
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def ok(self) -> int:
        return sum(item.succeeded for item in self.attempts)

    @property
    def not_found(self) -> int:
        return sum(item.status == 404 for item in self.attempts)

    @property
    def failures(self) -> int:
        return sum(not item.succeeded and item.status != 404 for item in self.attempts)

    @property
    def latencies(self) -> list[float]:
        return [item.latency for item in self.attempts if item.succeeded]

    @property
    def effective_rpm(self) -> float:
        return self.ok * 60 / self.elapsed if self.elapsed > 0 else 0.0

    @property
    def avg_latency(self) -> float:
        values = self.latencies
        return sum(values) / len(values) if values else 0.0

    @property
    def p95_latency(self) -> float:
        values = sorted(self.latencies)
        return values[min(len(values) - 1, int(len(values) * 0.95))] if values else 0.0

    @property
    def status(self) -> str:
        if self.completed:
            return "PASS"
        failure = self.attempts[-1] if self.attempts else None
        if failure and failure.status == 429:
            return "429"
        return "FAIL"


def parse_args() -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rates",
        default=DEFAULT_RATES,
        help="Comma-separated rates in requests/minute (default: %(default)s)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=DEFAULT_DURATION,
        help="Seconds to sustain each rate (default: 900 = 15 minutes)",
    )
    parser.add_argument(
        "--cooldown",
        type=float,
        default=DEFAULT_COOLDOWN,
        help="Seconds to wait between tested rates (default: 900 = 15 minutes)",
    )
    parser.add_argument(
        "--pages-csv",
        type=Path,
        default=DEFAULT_PAGES_CSV,
        help="CSV containing distinct wiki page titles in its 'name' column",
    )
    parser.add_argument(
        "--page", help="Use a single page title instead of distinct titles from the CSV"
    )
    parser.add_argument(
        "--timeout", type=float, default=10.0, help="Per-request timeout in seconds"
    )
    parser.add_argument(
        "--start-delay",
        type=float,
        default=0.0,
        help="Seconds to wait before sending the first request (default: 0)",
    )
    parser.add_argument(
        "--wait-retry-after",
        action="store_true",
        help="Sleep for Retry-After or the Cloudflare challenge refresh hint before exiting",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the planned schedule only"
    )
    return parser.parse_args()


def parse_rates(raw: str) -> list[float]:
    """Parse and validate a comma-separated list of req/min values."""
    rates = [float(part.strip()) for part in raw.split(",") if part.strip()]
    if not rates or any(rate <= 0 for rate in rates):
        raise ValueError("rates must be a comma-separated list of positive numbers")
    return rates


def load_titles(csv_path: Path, single_page: str | None) -> list[str]:
    """Load distinct wiki page titles from the song database."""
    if single_page:
        return [single_page]
    with csv_path.open(newline="", encoding="utf-8") as handle:
        titles = sorted(
            {row["name"].strip() for row in csv.DictReader(handle) if row.get("name")}
        )
    if not titles:
        raise ValueError(f"No page titles found in {csv_path}")
    return titles


def _rate_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Keep headers that may reveal rate-limit or Cloudflare information."""
    return {
        name: value
        for name, value in headers.items()
        if name.lower().startswith(HEADER_PREFIXES)
    }


async def send_probe(
    session: aiohttp.ClientSession, url: str, rpm: float, title: str
) -> Attempt:
    """Send one request to a distinct page and capture the full response."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    try:
        async with session.get(url + quote(title, safe="")) as response:
            latency = loop.time() - started
            headers = dict(response.headers)
            if response.status == 200:
                payload = await response.json(content_type=None)
                error = (
                    None
                    if isinstance(payload, dict)
                    and isinstance(payload.get("source"), str)
                    else "missing source"
                )
                body = await response.text(errors="replace") if error else ""
                return Attempt(
                    rpm,
                    title,
                    200,
                    latency,
                    challenge_refresh=parse_challenge_refresh(body),
                    headers=headers,
                    body=body,
                    error=error,
                )
            body = await response.text(errors="replace")
            return Attempt(
                rpm,
                title,
                response.status,
                latency,
                retry_after=parse_retry_after(response.headers.get("Retry-After")),
                challenge_refresh=parse_challenge_refresh(body),
                cookie_wait=parse_cookie_wait(response.headers),
                cloudflare=is_cloudflare_response(response.headers),
                headers=headers,
                body=body,
            )
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
        return Attempt(
            rpm,
            title,
            0,
            loop.time() - started,
            error=f"{type(error).__name__}: {error}",
        )


def _format_duration(seconds: float) -> str:
    """Format a duration as mm:ss."""
    total = round(seconds)
    return f"{total // 60:02d}:{total % 60:02d}"


def _print_progress(summary: RateSummary, elapsed: float) -> None:
    """Print a one-line status update for the current rate."""
    print(
        f"  {_paint('··', '36')} {_format_duration(elapsed)} / {_format_duration(summary.duration)}"
        f" │ {len(summary.attempts)} req │ {summary.ok} OK · {summary.not_found} 404 ·"
        f" {summary.failures} fail │ avg {summary.avg_latency:.2f}s"
    )


def _print_rate_result(summary: RateSummary) -> None:
    """Print the per-rate outcome line."""
    icon = _paint("✓", "32") if summary.completed else _paint("✗", "31")
    print(
        f"  {icon} {summary.rpm:g} req/min · {_format_duration(summary.elapsed)} ·"
        f" {summary.ok} OK · {summary.not_found} 404 · {summary.failures} fail ·"
        f" avg {summary.avg_latency:.2f}s · p95 {summary.p95_latency:.2f}s ·"
        f" effective {summary.effective_rpm:.1f} rpm"
    )


async def probe_rate(
    session: aiohttp.ClientSession,
    url: str,
    rpm: float,
    titles: list[str],
    *,
    duration: float,
    progress_interval: float,
    start_index: int = 0,
) -> tuple[RateSummary, int]:
    """Sustain one req/min rate for ``duration`` seconds using distinct titles."""
    loop = asyncio.get_running_loop()
    window_start = loop.time()
    window_end = window_start + duration
    summary = RateSummary(rpm=rpm, duration=duration)
    interval = 60.0 / rpm
    next_at = window_start
    last_progress = window_start
    index = start_index
    while True:
        next_at += interval
        if next_at >= window_end:
            break
        if (wait := next_at - loop.time()) > 0:
            await asyncio.sleep(wait)
        title = titles[index % len(titles)]
        index += 1
        attempt = await send_probe(session, url, rpm, title)
        summary.attempts.append(attempt)
        now = loop.time()
        if now - last_progress >= progress_interval:
            _print_progress(summary, now - window_start)
            last_progress = now
        if not attempt.succeeded and attempt.status != 404:
            summary.elapsed = now - window_start
            return summary, index
    summary.elapsed = loop.time() - window_start
    summary.completed = True
    _print_rate_result(summary)
    return summary, index


def _draw_table(headers: list[str], rows: list[list[str]]) -> str:
    """Render a Unicode box table with right-aligned numeric columns."""
    widths = [
        max(len(header), *(len(row[index]) for row in rows))
        for index, header in enumerate(headers)
    ]
    top = "╭" + "┬".join("─" * (width + 2) for width in widths) + "╮"
    middle = "├" + "┼".join("─" * (width + 2) for width in widths) + "┤"
    bottom = "╰" + "┴".join("─" * (width + 2) for width in widths) + "╯"

    def line(cells: list[str]) -> str:
        return (
            "│"
            + "│".join(f" {cell:>{width}} " for cell, width in zip(cells, widths))
            + "│"
        )

    return "\n".join([top, line(headers), middle, *(line(row) for row in rows), bottom])


def print_summary(results: list[RateSummary]) -> None:
    """Print a recapitulative table for every tested rate."""
    print()
    print(_paint("╔" + "═" * 76 + "╗", "36"))
    print(_paint("║", "36") + "  Recapitulative summary".ljust(76) + _paint("║", "36"))
    print(_paint("╚" + "═" * 76 + "╝", "36"))
    headers = [
        "Rate (rpm)",
        "Sustained",
        "OK",
        "404",
        "Fail",
        "Avg",
        "P95",
        "Effective",
        "Status",
    ]
    rows = [
        [
            f"{item.rpm:g}",
            _format_duration(item.elapsed),
            str(item.ok),
            str(item.not_found),
            str(item.failures),
            f"{item.avg_latency:.2f}s",
            f"{item.p95_latency:.2f}s",
            f"{item.effective_rpm:.1f}",
            _paint(item.status, "32" if item.completed else "31"),
        ]
        for item in results
    ]
    print(_draw_table(headers, rows))


def _print_failure(failure: Attempt) -> None:
    """Print the full non-200 response for the first failure."""
    edge = " (Cloudflare)" if failure.cloudflare else ""
    detail = f"status={failure.status}" if failure.status else failure.error
    print(f"\nFirst non-200 response on {failure.title!r}:")
    print(
        f"  stopped: {detail}{edge}, Retry-After={failure.retry_after}, "
        f"Challenge refresh hint={failure.challenge_refresh}, "
        f"CF cookie wait={failure.cookie_wait}"
    )
    if failure.headers:
        print("  response headers:")
        for key, value in sorted(failure.headers.items()):
            print(f"    {key}: {value}")
    if failure.body:
        print("  response body:")
        print(indent(failure.body, "    "))


def cooldown_hint(attempt: Attempt | None) -> float:
    """Return the longest wait suggested by Retry-After, challenge, or cookie."""
    if attempt is None:
        return 0.0
    return max(
        attempt.retry_after or 0.0,
        attempt.challenge_refresh or 0.0,
        attempt.cookie_wait or 0.0,
    )


def cooldown_source(attempt: Attempt | None) -> str:
    """Name the source of the longest suggested wait."""
    if attempt is None:
        return "cooldown"
    candidates = {
        "Retry-After": attempt.retry_after or 0.0,
        "challenge refresh": attempt.challenge_refresh or 0.0,
        "__cf_bm cookie": attempt.cookie_wait or 0.0,
    }
    return max(candidates, key=candidates.get)


def _print_footer(results: list[RateSummary], url: str) -> None:
    """Print the verdict, full first failure, and observed edge headers."""
    if passing := [item.rpm for item in results if item.completed]:
        print(
            _paint(
                f"\nHighest sustained rate: {max(passing):g} req/min "
                f"({sum(item.ok for item in results)} successful requests, no failures)",
                "32",
            )
        )
    else:
        print(_paint("\nNo rate completed its full window.", "31"))

    failed = [item for item in results if not item.completed]
    if failed and failed[-1].attempts:
        _print_failure(failed[-1].attempts[-1])
    else:
        first_non_200 = next(
            (
                item
                for result in results
                for item in result.attempts
                if not item.succeeded
            ),
            None,
        )
        if first_non_200:
            _print_failure(first_non_200)

    observed = {
        key: value
        for result in results
        for attempt in result.attempts
        for key, value in _rate_headers(attempt.headers).items()
    }
    if observed:
        print("\nRate-limit/edge headers observed:")
        for key, value in sorted(observed.items()):
            print(f"  {key}: {value}")

    last_failure = next(
        (
            item
            for result in reversed(results)
            for item in reversed(result.attempts)
            if not item.succeeded
        ),
        None,
    )
    if (hint := cooldown_hint(last_failure)) > 0:
        source = cooldown_source(last_failure)
        print(
            f"\nRespect {source}: wait at least {hint:.0f}s ({_format_duration(hint)}) "
            "before probing again."
        )
    print(f"Endpoint: {url}")


async def main() -> None:
    """Run the sustained probes and print the recapitulative summary."""
    args = parse_args()
    rates = parse_rates(args.rates)
    titles = load_titles(args.pages_csv, args.page)
    url = API_PAGE_ENDPOINT
    progress_interval = max(15.0, args.duration / 10)
    if args.dry_run:
        total = sum(round(rate * args.duration / 60) for rate in rates)
        print(f"Would send ~{total} requests to {len(titles)} distinct pages")
        print(f"Rates: {', '.join(f'{rate:g}' for rate in rates)} req/min")
        print(
            f"Duration: {_format_duration(args.duration)} per rate, "
            f"cooldown: {_format_duration(args.cooldown)}"
        )
        return

    print(_paint("╭" + "─" * 76 + "╮", "36"))
    print(
        _paint("│", "36")
        + "  Fandom API sustained rate probe".ljust(76)
        + _paint("│", "36")
    )
    print(_paint("╰" + "─" * 76 + "╯", "36"))
    print(f"Endpoint : {url}")
    print(
        f"Pages    : {len(titles)} distinct titles"
        + (f" ({args.page})" if args.page else f" from {args.pages_csv}")
    )
    print(f"Rates    : {', '.join(f'{rate:g}' for rate in rates)} req/min")
    print(
        f"Window   : {_format_duration(args.duration)} per rate  |  "
        f"Cooldown: {_format_duration(args.cooldown)}"
    )

    if args.start_delay > 0:
        print(
            _paint(
                f"  ❄ initial wait {_format_duration(args.start_delay)} before first rate...",
                "36",
            )
        )
        await asyncio.sleep(args.start_delay)

    timeout = aiohttp.ClientTimeout(total=args.timeout)
    results: list[RateSummary] = []
    title_index = 0
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for position, rate in enumerate(rates, start=1):
            label = _paint(f"{rate:g} req/min", "1;34")
            window = _format_duration(args.duration)
            print(f"\n[{position}/{len(rates)}] {label} — sustained {window}")
            summary, title_index = await probe_rate(
                session,
                url,
                rate,
                titles,
                duration=args.duration,
                progress_interval=progress_interval,
                start_index=title_index,
            )
            results.append(summary)
            if not summary.completed:
                break
            if position < len(rates) and args.cooldown > 0:
                print(
                    _paint(
                        f"  ❄ cooldown {_format_duration(args.cooldown)} before next rate...",
                        "36",
                    )
                )
                await asyncio.sleep(args.cooldown)

    print_summary(results)
    _print_footer(results, url)
    last_failure = next(
        (
            item
            for result in reversed(results)
            for item in reversed(result.attempts)
            if not item.succeeded
        ),
        None,
    )
    if (hint := cooldown_hint(last_failure)) > 0 and args.wait_retry_after:
        print(f"Waiting {hint:.0f}s ({_format_duration(hint)}) before exiting...")
        await asyncio.sleep(hint)


if __name__ == "__main__":
    asyncio.run(main())
