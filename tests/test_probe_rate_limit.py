import pytest

from noplp.probe_rate_limit import (
    DEFAULT_COOLDOWN,
    DEFAULT_DURATION,
    DEFAULT_RATES,
    Attempt,
    RateSummary,
    _draw_table,
    _print_failure,
    cooldown_hint,
    load_titles,
    parse_challenge_refresh,
    parse_rates,
    print_summary,
)


def test_defaults_probe_above_60_rpm_for_15_minutes_with_15_minute_cooldown():
    assert DEFAULT_DURATION == 900
    assert DEFAULT_COOLDOWN == 900
    assert all(rate > 60 for rate in parse_rates(DEFAULT_RATES))


def test_parse_rates_accepts_comma_separated_rpm():
    assert parse_rates(" 60, 120,240 ") == [60.0, 120.0, 240.0]


@pytest.mark.parametrize("raw", ["", "0", "60,-10", "60,abc"])
def test_parse_rates_rejects_invalid_values(raw):
    with pytest.raises(ValueError):
        parse_rates(raw)


def test_load_titles_deduplicates_names_and_supports_single_page(tmp_path):
    csv_path = tmp_path / "songs.csv"
    csv_path.write_text(
        "name,singer\nSong B,Singer B\nSong A,Singer A\nSong B,Singer B\n",
        encoding="utf-8",
    )

    assert load_titles(csv_path, None) == ["Song A", "Song B"]
    assert load_titles(csv_path, "Donne-moi_le_temps") == ["Donne-moi_le_temps"]


def test_rate_summary_metrics():
    summary = RateSummary(
        rpm=60,
        duration=300,
        elapsed=300,
        completed=True,
        attempts=[
            Attempt(60, "A", 200, 0.02),
            Attempt(60, "B", 200, 0.06),
            Attempt(60, "C", 404, 0.03),
        ],
    )

    assert (summary.ok, summary.not_found, summary.failures) == (2, 1, 0)
    assert summary.avg_latency == pytest.approx(0.04)
    assert summary.p95_latency == pytest.approx(0.06)
    assert summary.effective_rpm == pytest.approx(0.4)
    assert summary.status == "PASS"


def test_draw_table_aligns_headers_and_rows():
    output = _draw_table(["Rate", "OK"], [["60", "300"], ["120", "0"]])

    assert output.startswith("╭")
    assert output.endswith("╯")
    assert "│ Rate │  OK │" in output
    assert "│   60 │ 300 │" in output
    assert "│  120 │   0 │" in output


def test_parse_challenge_refresh_extracts_meta_refresh_delay():
    body = '<html><head><meta http-equiv="refresh" content="360"></head></html>'
    assert parse_challenge_refresh(body) == 360.0
    assert parse_challenge_refresh('<meta content="120" http-equiv=refresh>') == 120.0
    assert parse_challenge_refresh("<html><body>OK</body></html>") is None


def test_cooldown_hint_prefers_longest_available_delay():
    assert cooldown_hint(None) == 0.0
    assert cooldown_hint(Attempt(70, "A", 429, 0.1, challenge_refresh=360)) == 360.0
    assert cooldown_hint(Attempt(70, "A", 429, 0.1, retry_after=600)) == 600.0
    assert (
        cooldown_hint(Attempt(70, "A", 429, 0.1, retry_after=60, challenge_refresh=360))
        == 360.0
    )


def test_print_summary_and_failure_show_full_response(capsys):
    failure = Attempt(
        120,
        "Song X",
        429,
        0.1,
        retry_after=300,
        challenge_refresh=360,
        cloudflare=True,
        headers={"Retry-After": "300", "Content-Type": "text/html"},
        body="<html><body>Rate limited</body></html>",
    )
    passing = RateSummary(
        60, 300, elapsed=300, completed=True, attempts=[Attempt(60, "A", 200, 0.03)]
    )
    stopped = RateSummary(120, 300, elapsed=42, completed=False, attempts=[failure])

    print_summary([passing, stopped])
    _print_failure(failure)

    output = capsys.readouterr().out
    assert "Recapitulative summary" in output
    assert "PASS" in output
    assert "429" in output
    assert "Content-Type: text/html" in output
    assert "<html><body>Rate limited</body></html>" in output
    assert "Challenge refresh hint=360" in output
