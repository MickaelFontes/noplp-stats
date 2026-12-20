import asyncio
from unittest.mock import AsyncMock, call

import pytest
from aiolimiter import AsyncLimiter

from noplp.create_database import individual_song_scrap, print_scrapping_progress
from noplp.exceptions import ScrapperGetPageError
from noplp.scrapper import Scrapper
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


def test_get_song_uses_backoff_for_rate_limited_responses(monkeypatch):
    session = _RateLimitedSession()
    sleep = AsyncMock()
    monkeypatch.setattr("noplp.scrapper.asyncio.sleep", sleep)
    scrapper = Scrapper(ratelimit=AsyncLimiter(3, 1))

    async def get_song():
        with pytest.raises(ScrapperGetPageError):
            await scrapper.get_song("song", session)

    asyncio.run(get_song())

    assert session.request_count == 3
    assert sleep.await_args_list == [call(5), call(10)]


def test_individual_scrapes_use_isolated_parser_instances(monkeypatch):
    songs = {
        "Song%20A": Song("Song A", "Singer A", "", [], [], [], []),
        "Song%20B": Song("Song B", "Singer B", "", [], [], [], []),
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
