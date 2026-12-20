import asyncio
from unittest.mock import AsyncMock, call

import pytest
from aiolimiter import AsyncLimiter

from noplp.exceptions import ScrapperGetPageError
from noplp.scrapper import Scrapper


@pytest.mark.parametrize(
    "source",
    [
        "Interprète: Example Artist",
        "Interprète  Example Artist",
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
