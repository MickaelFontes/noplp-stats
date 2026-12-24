import asyncio
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import AsyncMock, call

import pytest
from aiolimiter import AsyncLimiter

from noplp.create_database import individual_song_scrap, print_scrapping_progress
from noplp.exceptions import ScrapperGetPageError
from noplp.scrapers.scrapper import Scrapper
from noplp.scrapers.wiki_api import (
    API_PAGE_ENDPOINT,
    BACKOFF_BASE_SECONDS,
    MAX_BACKOFF_SECONDS,
    RECOVERY_SUCCESS_COUNT,
    WikiRateLimiter,
    create_wiki_rate_limiter,
    fetch_wiki_page,
    get_retry_delay,
    is_cloudflare_response,
    parse_retry_after,
)
from noplp.song import Song


def test_scrapping_progress_includes_throughput_based_eta(monkeypatch, capsys):
    monkeypatch.setattr("noplp.create_database.time.monotonic", lambda: 25.0)

    print_scrapping_progress(completed=5, total=15, started_at=15.0)

    assert capsys.readouterr().out == (
        "Scrapping progress: 5/15 pages (33%), ETA 0:00:20\n"
    )


@pytest.mark.parametrize(
    "source",
    [
        "Interprète: Example Artist",
        "Interprète  Example Artist",
        "]]Interprète : Example Artist",
    ],
)
def test_extract_singer_accepts_colon_or_whitespace_separator(source):
    scrapper = Scrapper(singer_required=True)
    scrapper._data = {"source": source}

    assert scrapper.extract_singer() == "Example Artist"


@pytest.mark.parametrize(
    ("line", "expected_category"),
    [
        ("# 21 décembre 2026 : Maestro - Chanson cadeau", "Chanson cadeau"),
        ("# 21 décembre 2026 : Maestro", "Maestro"),
        ("# 22 décembre 2026 : Encore et encore", "Encore et encore"),
    ],
)
def test_process_categories_line_accepts_new_categories(line, expected_category):
    scrapper = Scrapper()

    assert scrapper.process_categories_line(line) == (expected_category, -1)


def test_extract_dates_includes_date_template_occurrences():
    scrapper = Scrapper()
    scrapper._title = "Disparue"
    scrapper._data = {
        "source": (
            "==Dates de sortie==\n"
            "{{Date de sortie|21|décembre|2026|phase=finale|prise=oui|"
            "émission=2ème émission - Encore et encore}}\n"
            "==Trous=="
        )
    }

    assert scrapper.extract_dates() == (
        [date(2026, 12, 21)],
        ["Encore et encore"],
        [-1],
        [2],
    )


class _RateLimitedResponse:
    status = 429
    url = "https://example.test/song"
    headers = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def text(self):
        return "rate limited"


class _RateLimitedSession:
    def __init__(self):
        self.request_count = 0

    def get(self, _url):
        self.request_count += 1
        return _RateLimitedResponse()


class _NotFoundResponse(_RateLimitedResponse):
    status = 404


class _NotFoundSession(_RateLimitedSession):
    def get(self, _url):
        self.request_count += 1
        return _NotFoundResponse()


class _SuccessfulResponse:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def json(self, content_type=None):
        assert content_type is None
        return {"title": "Song A", "source": "wikitext"}


class _SuccessfulSession:
    def __init__(self):
        self.requested_urls = []

    def get(self, url):
        self.requested_urls.append(url)
        return _SuccessfulResponse()


def test_fetch_wiki_page_encodes_titles_and_returns_api_data():
    session = _SuccessfulSession()

    page_data = asyncio.run(fetch_wiki_page("Song A", session, AsyncLimiter(10, 1)))

    assert page_data == {"title": "Song A", "source": "wikitext"}
    assert session.requested_urls == [f"{API_PAGE_ENDPOINT}Song%20A"]


def test_wiki_rate_limiter_uses_the_common_one_request_per_second_policy():
    limiter = create_wiki_rate_limiter()

    assert limiter.max_rate == 90
    assert limiter.time_period == 60


def test_get_song_uses_backoff_for_rate_limited_responses(monkeypatch):
    session = _RateLimitedSession()
    sleep = AsyncMock()
    monkeypatch.setattr("noplp.scrapers.wiki_api.asyncio.sleep", sleep)
    scrapper = Scrapper(ratelimit=AsyncLimiter(3, 1))

    async def get_song():
        with pytest.raises(ScrapperGetPageError):
            await scrapper.get_song("song", session)

    asyncio.run(get_song())

    assert session.request_count == 3
    assert sleep.await_args_list == [call(5), call(10)]


def test_get_song_does_not_retry_missing_page(monkeypatch):
    session = _NotFoundSession()
    sleep = AsyncMock()
    monkeypatch.setattr("noplp.scrapers.wiki_api.asyncio.sleep", sleep)
    scrapper = Scrapper(ratelimit=AsyncLimiter(3, 1))

    async def get_song():
        with pytest.raises(ScrapperGetPageError, match="was not found"):
            await scrapper.get_song("song", session)

    asyncio.run(get_song())

    assert session.request_count == 1
    sleep.assert_not_awaited()


class _ScriptedResponse:
    def __init__(self, status=200, headers=None, body="", payload=None):
        self.status = status
        self.headers = headers or {}
        self._body = body
        self._payload = (
            payload
            if payload is not None
            else {"title": "Song A", "source": "wikitext"}
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def text(self):
        return self._body

    async def json(self, content_type=None):
        assert content_type is None
        return self._payload


class _ScriptedSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.request_times = []

    def get(self, _url):
        self.request_times.append(asyncio.get_running_loop().time())
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, None),
        ("bad-date", None),
        ("12", 12.0),
        (" 2.5 ", 2.5),
        ("-5", 0.0),
    ],
)
def test_parse_retry_after_accepts_seconds(header, expected):
    assert parse_retry_after(header) == expected


def test_parse_retry_after_accepts_http_date():
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=42)
    header = format_datetime(retry_at, usegmt=True)

    delay = parse_retry_after(header)

    assert 40 <= delay <= 43


def test_get_retry_delay_honors_and_caps_retry_after():
    cloudflare_headers = {
        "Retry-After": "9999",
        "cf-ray": "abc",
        "Server": "cloudflare",
    }

    assert get_retry_delay(cloudflare_headers, 1) == MAX_BACKOFF_SECONDS
    assert get_retry_delay({}, 1) == BACKOFF_BASE_SECONDS
    assert get_retry_delay({}, 2) == BACKOFF_BASE_SECONDS * 2
    assert is_cloudflare_response(cloudflare_headers)
    assert not is_cloudflare_response({})


def test_cloudflare_429_honors_retry_after_and_slows_shared_limiter():
    cloudflare_429 = _ScriptedResponse(
        status=429,
        headers={"Retry-After": "0.05", "cf-ray": "abc", "cf-mitigated": "challenge"},
        body="<html>Cloudflare rate limit</html>",
    )
    session = _ScriptedSession([cloudflare_429, _ScriptedResponse()])
    limiter = create_wiki_rate_limiter()

    page_data = asyncio.run(fetch_wiki_page("Song A", session, limiter))

    assert page_data == {"title": "Song A", "source": "wikitext"}
    assert len(session.request_times) == 2
    assert session.request_times[1] - session.request_times[0] >= 0.05
    assert limiter.time_period == 120


def test_cloudflare_503_challenge_is_retried():
    challenge = _ScriptedResponse(
        status=503,
        headers={"cf-mitigated": "challenge", "Retry-After": "0.02"},
        body="challenge",
    )
    session = _ScriptedSession([challenge, _ScriptedResponse()])

    page_data = asyncio.run(
        fetch_wiki_page("Song A", session, create_wiki_rate_limiter())
    )

    assert page_data == {"title": "Song A", "source": "wikitext"}
    assert len(session.request_times) == 2
    assert session.request_times[1] - session.request_times[0] >= 0.02


def test_shared_cooldown_pauses_concurrent_requests():
    cloudflare_429 = _ScriptedResponse(
        status=429, headers={"Retry-After": "0.2", "cf-ray": "abc"}, body="rate limited"
    )
    first_session = _ScriptedSession([cloudflare_429, _ScriptedResponse()])
    second_session = _ScriptedSession([_ScriptedResponse()])
    limiter = WikiRateLimiter(max_rate=10, time_period=1)

    async def run_concurrently():
        await asyncio.gather(
            fetch_wiki_page("Song A", first_session, limiter),
            fetch_wiki_page("Song B", second_session, limiter),
        )

    asyncio.run(run_concurrently())

    assert len(first_session.request_times) == 2
    assert len(second_session.request_times) == 1
    # The second request must wait for the shared cooldown triggered by the first 429.
    assert second_session.request_times[0] - first_session.request_times[0] >= 0.2


def test_limiter_recovers_base_rate_after_sustained_successes():
    limiter = create_wiki_rate_limiter()
    limiter.pause(0)
    assert limiter.time_period == 120

    for _ in range(RECOVERY_SUCCESS_COUNT):
        limiter.record_success()

    assert limiter.time_period == 60


def test_non_retryable_status_fails_fast(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr("noplp.scrapers.wiki_api.asyncio.sleep", sleep)
    session = _ScriptedSession([_ScriptedResponse(status=403, body="Forbidden")])

    with pytest.raises(ScrapperGetPageError, match="403: Forbidden"):
        asyncio.run(fetch_wiki_page("Song A", session, create_wiki_rate_limiter()))

    assert len(session.request_times) == 1
    sleep.assert_not_awaited()


def test_individual_scrapes_use_isolated_parser_instances(monkeypatch):
    songs = {
        "Song A": Song("Song A", "Singer A", "", [], [], [], []),
        "Song B": Song("Song B", "Singer B", "", [], [], [], []),
    }
    instances = []

    class _SongScrapper:
        def __init__(self, *, singer_required, ratelimit):
            assert singer_required
            self.ratelimit = ratelimit
            instances.append(self)

        async def get_song(self, page, _session):
            await asyncio.sleep(0)
            return songs[page]

    monkeypatch.setattr("noplp.create_database.Scrapper", _SongScrapper)
    all_songs = []
    ratelimit = AsyncLimiter(10, 1)

    async def scrape_songs():
        await asyncio.gather(
            individual_song_scrap("Song A", None, all_songs, ratelimit),
            individual_song_scrap("Song B", None, all_songs, ratelimit),
        )

    asyncio.run(scrape_songs())

    assert {song.title: song.singer for song in all_songs} == {
        "Song A": "Singer A",
        "Song B": "Singer B",
    }
    assert len(instances) == 2
    assert instances[0] is not instances[1]
    assert all(instance.ratelimit is ratelimit for instance in instances)
