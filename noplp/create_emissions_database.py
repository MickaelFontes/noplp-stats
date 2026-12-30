"""Create queryable emission and song-page reconciliation CSV files."""

import argparse
import asyncio
import csv
import logging
import re
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

import aiohttp

from noplp.scrapers.emission_scrapper import (
    EmissionRecord,
    EmissionSong,
    add_maestro_win_counts,
    parse_global_emission_pages,
    parse_month_emissions,
)
from noplp.exceptions import ScrapperGetPageError
from noplp.scrapers.wiki_api import create_wiki_rate_limiter, fetch_wiki_page

EMISSION_FIELDS = (
    "emission_id",
    "page",
    "date",
    "number",
    "maestro",
    "challenger",
    "winner",
    "winner_role",
    "maestro_won",
    "consecutive_maestro_wins",
    "global_maestro_wins",
    "maestro_gain_euros",
    "is_special",
    "special_type",
    "format_type",
)

# Song pages from the old "ancienne formule" era often omit the emission number;
# the song scraper defaults it to 0, while a single-emission day is legitimately 1.
ANCIENNE_FORMULE_LAST_DATE = date(2014, 4, 2)
SONG_FIELDS = (
    "emission_id",
    "date",
    "page",
    "number",
    "phase",
    "points",
    "song",
    "selected",
    "gain_euros",
)
MISMATCH_FIELDS = (
    "date",
    "song",
    "issue",
    "emission_id",
    "emission_page",
    "phase",
    "expected_category",
    "expected_points",
    "expected_gain_euros",
    "song_page_category",
    "song_page_points",
    "expected_emission",
    "song_page_emission",
)


async def scrape_all_emissions() -> list[EmissionRecord]:
    """Fetch the global index and parse every linked month page."""
    ratelimit = create_wiki_rate_limiter()
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=30)
    ) as session:
        index_page = await fetch_wiki_page(
            "Liste_globale_des_émissions", session, ratelimit
        )
        if index_page is None:
            raise ScrapperGetPageError("The global emission list page is missing.")
        pages = parse_global_emission_pages(index_page["source"])
        logging.info("Found %s emission month pages.", len(pages))

        semaphore = asyncio.Semaphore(5)

        async def scrape_month(page: str) -> list[EmissionRecord]:
            async with semaphore:
                page_data = await fetch_wiki_page(page, session, ratelimit)
            if page_data is None:
                logging.info("Skipping missing month page %s.", page)
                return []
            if not (records := parse_month_emissions(page, page_data["source"])):
                logging.warning("No parseable emission entries found on %s.", page)
            return records

        records = [
            record
            for month_records in await asyncio.gather(
                *(scrape_month(page) for page in pages)
            )
            for record in month_records
        ]
    add_maestro_win_counts(records)
    return records


def emission_rows(records: list[EmissionRecord]) -> list[dict[str, object]]:
    """Convert emissions to flat CSV rows."""
    return [
        {
            "emission_id": record.emission_id,
            "page": record.page,
            "date": record.date.isoformat(),
            "number": record.number,
            "maestro": record.maestro,
            "challenger": record.challenger,
            "winner": record.winner,
            "winner_role": record.winner_role,
            "maestro_won": record.maestro_won,
            "consecutive_maestro_wins": record.consecutive_maestro_wins,
            "global_maestro_wins": record.global_maestro_wins,
            "maestro_gain_euros": record.maestro_gain_euros,
            "is_special": record.is_special,
            "special_type": record.special_type,
            "format_type": record.format_type,
        }
        for record in records
    ]


def emission_song_rows(records: list[EmissionRecord]) -> list[dict[str, object]]:
    """Convert emission song choices and performances to flat CSV rows."""
    return [
        {
            "emission_id": record.emission_id,
            "date": record.date.isoformat(),
            "page": record.page,
            "number": record.number,
            "phase": song.phase,
            "points": song.points,
            "song": song.song,
            "selected": song.selected,
            "gain_euros": song.gain_euros,
        }
        for record in records
        for song in record.songs
    ]


def find_song_page_mismatches(
    records: list[EmissionRecord],
    song_database_path: str | Path = "data/db_songs.csv",
) -> list[dict[str, object]]:
    """Compare selected emission songs with parsed song-page occurrences."""
    song_path = Path(song_database_path)
    with song_path.open(encoding="utf-8", newline="") as file:
        song_rows = list(csv.DictReader(file))

    emission_by_key: dict[
        tuple[str, str], list[tuple[EmissionRecord, EmissionSong]]
    ] = defaultdict(list)
    song_by_key: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for record in records:
        for song in record.songs:
            if song.selected:
                emission_by_key[
                    (record.date.isoformat(), _normalize_title(song.song))
                ].append((record, song))
    for song_row in song_rows:
        if song_row.get("date") and song_row.get("name"):
            song_by_key[
                (song_row["date"][:10], _normalize_title(song_row["name"]))
            ].append(song_row)

    return [
        mismatch
        for key in sorted(set(emission_by_key) | set(song_by_key))
        for mismatch in _occurrence_mismatches(
            key, emission_by_key.get(key, []), song_by_key.get(key, [])
        )
    ]


def _occurrence_mismatches(
    key: tuple[str, str],
    emission_matches: list[tuple[EmissionRecord, EmissionSong]],
    song_matches: list[dict[str, str]],
) -> list[dict[str, object]]:
    emission_matches = sorted(
        emission_matches,
        key=lambda item: (
            _expected_emission(item[0])
            if _expected_emission(item[0]) is not None
            else 0
        ),
    )
    song_matches = sorted(
        song_matches,
        key=lambda item: (
            _to_int(item.get("emissions"))
            if _to_int(item.get("emissions")) is not None
            else 0
        ),
    )
    mismatches = _compare_occurrence_pairs(key, emission_matches, song_matches)
    if len(emission_matches) > len(song_matches):
        mismatches.extend(
            {
                "date": key[0],
                "song": song.song,
                "issue": "missing_song_page_occurrence",
                "emission_id": record.emission_id,
                "emission_page": record.page,
                "phase": song.phase,
                "expected_category": _expected_category(song),
                "expected_points": song.points,
                "expected_gain_euros": song.gain_euros,
                "song_page_category": "",
                "song_page_points": "",
                "expected_emission": _expected_emission(record),
                "song_page_emission": "",
            }
            for record, song in emission_matches[len(song_matches) :]
        )
    if len(song_matches) > len(emission_matches):
        mismatches.extend(
            {
                "date": key[0],
                "song": song_row["name"],
                "issue": "missing_emission_occurrence",
                "emission_id": "",
                "emission_page": "",
                "phase": "",
                "expected_category": "",
                "expected_points": "",
                "expected_gain_euros": "",
                "song_page_category": song_row.get("category", ""),
                "song_page_points": song_row.get("points", ""),
                "expected_emission": "",
                "song_page_emission": song_row.get("emissions", ""),
            }
            for song_row in song_matches[len(emission_matches) :]
        )
    return mismatches


def _compare_occurrence_pairs(
    key: tuple[str, str],
    emission_matches: list[tuple[EmissionRecord, EmissionSong]],
    song_matches: list[dict[str, str]],
) -> list[dict[str, object]]:
    mismatches: list[dict[str, object]] = []
    for (record, song), song_row in zip(emission_matches, song_matches):
        expected_category = _expected_category(song)
        actual_category = song_row.get("category", "")
        issues = []
        if expected_category and expected_category != actual_category:
            issues.append("category_mismatch")
        if song.points is not None and _to_int(song_row.get("points")) != song.points:
            issues.append("points_mismatch")
        expected_emission = _expected_emission(record)
        actual_emission = _to_int(song_row.get("emissions"))
        if expected_emission is not None and actual_emission != expected_emission:
            is_legacy_unknown_emission = (
                record.date <= ANCIENNE_FORMULE_LAST_DATE
                and actual_emission in set(None, 0)
            )
            if not is_legacy_unknown_emission:
                issues.append("emission_number_mismatch")
        for issue in issues:
            mismatches.append(
                {
                    "date": key[0],
                    "song": song.song,
                    "issue": issue,
                    "emission_id": record.emission_id,
                    "emission_page": record.page,
                    "phase": song.phase,
                    "expected_category": expected_category,
                    "expected_points": song.points,
                    "expected_gain_euros": song.gain_euros,
                    "song_page_category": actual_category,
                    "song_page_points": song_row.get("points", ""),
                    "expected_emission": expected_emission,
                    "song_page_emission": song_row.get("emissions", ""),
                }
            )
    return mismatches


def _expected_category(song: EmissionSong) -> str:
    if song.gain_euros is not None:
        return "Ancienne formule"
    if song.points is not None:
        return "Points"
    return song.phase


def _expected_emission(record: EmissionRecord) -> int | None:
    if not record.number.isdigit():
        return None
    number = int(record.number)
    if record.special_type and any(
        name in record.special_type.casefold()
        for name in ("prime", "masters", "tournoi", "rencontre", "ligue", "enfants")
    ):
        return -number
    return number


def _to_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None and value.strip() else None
    except ValueError:
        return None


def write_emission_csvs(
    records: list[EmissionRecord],
    song_database_path: str | Path = "data/db_songs.csv",
    output_directory: str | Path = "data",
) -> None:
    """Write emission, song-choice, and discrepancy tables without touching song CSVs."""
    output_path = Path(output_directory)
    output_path.mkdir(parents=True, exist_ok=True)
    _write_csv(
        output_path / "db_emissions.csv", EMISSION_FIELDS, emission_rows(records)
    )
    _write_csv(
        output_path / "db_emission_songs.csv",
        SONG_FIELDS,
        emission_song_rows(records),
    )
    mismatches = find_song_page_mismatches(records, song_database_path)
    _write_csv(
        output_path / "db_emission_mismatches.csv",
        MISMATCH_FIELDS,
        mismatches,
    )


def _write_csv(
    path: Path, fields: tuple[str, ...], rows: list[dict[str, object]]
) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _normalize_title(title: str) -> str:
    decomposed = unicodedata.normalize("NFKD", title.casefold())
    ascii_title = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", " ", ascii_title).strip()


async def main() -> None:
    records = await scrape_all_emissions()
    write_emission_csvs(records)
    logging.info(
        "Wrote %s emission records and %s song rows.",
        len(records),
        sum(len(record.songs) for record in records),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build queryable NOPLP emission and reconciliation CSV files."
    )
    parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    asyncio.run(main())
