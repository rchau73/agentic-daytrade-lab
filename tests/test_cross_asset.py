"""BTC and traditional markets (#217): the fetch (fixtures, never the network), BTC's closes at
the US close, the rolling correlations, the regime flags, the store, the API, the week's report
section, the page's fixture, and that nothing in the bot reads any of it.

The synthetic world: US trading days from 2026-06-01 to Friday 2026-12-18; BTC follows the
Nasdaq-100 closely until 2026-11-26, then moves on its own, so the 30-day correlation falls
through +0.5 in the week of 2026-12-14. The Nasdaq-100 falls 3 % on 2026-12-15 and BTC 5 %.
"""

import json
import math
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.analyst import cli as analyst_cli
from agentic_daytrade_lab.analyst.narrative import statistics_only
from agentic_daytrade_lab.analyst.report import build_report, markdown
from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import MarketSummary
from agentic_daytrade_lab.research import cross_asset as ca
from agentic_daytrade_lab.research.cli import main as research_main
from agentic_daytrade_lab.research.store import BINANCE_SPOT, SCHEMA, ResearchStore
from tests.test_analyst import fixture_week
from tests.test_analyst import week as analyst_week
from tests.test_monitor import Clock, candles, quiet

SRC = Path(__file__).parents[1] / "src" / "agentic_daytrade_lab"
PAGE_FIXTURE = Path(__file__).parents[1] / "frontend" / "src" / "lib" / "markets.fixture.json"
NOW = datetime(2026, 12, 21, 4, 30, tzinfo=UTC)  # Monday 01:30 BRT; Sunday 23:30 in New York
FIRST = date(2026, 6, 1)
LAST = date(2026, 12, 18)
SPLIT = date(2026, 11, 26)
CRASH = date(2026, 12, 15)


def us_days(first: date, last: date) -> list[date]:
    out, d = [], first
    while d <= last:
        if d.weekday() < 5 and d not in NYSE_HOLIDAYS:
            out.append(d)
        d += timedelta(days=1)
    return out


def world() -> tuple[dict[str, ca.Closes], ca.Closes]:
    """The synthetic closes: every series and BTC at the US close."""
    rng = np.random.default_rng(217)
    days = us_days(FIRST, LAST)
    n = len(days)
    nasdaq = rng.normal(0, 0.012, n)
    own = rng.normal(0, 0.02, n)
    noise = rng.normal(0, 0.006, n)
    coupled = np.array([d < SPLIT for d in days])
    btc = np.where(coupled, 1.5 * nasdaq + noise, own)
    i = days.index(CRASH)
    nasdaq[i], btc[i] = math.log(0.97), math.log(0.95)

    def path(start: float, r: np.ndarray) -> ca.Closes:
        return {d: round(start * math.exp(x), 4) for d, x in zip(days, np.cumsum(r), strict=True)}

    yields = 4.0 + np.cumsum(-2 * nasdaq + rng.normal(0, 0.03, n))
    series: dict[str, ca.Closes] = {
        "SP500": path(6000, 0.8 * nasdaq + rng.normal(0, 0.004, n)),
        "NASDAQ100": path(21000, nasdaq),
        "DTWEXBGS": {
            d: v
            for d, v in path(120, -0.2 * nasdaq + rng.normal(0, 0.003, n)).items()
            if d <= LAST - timedelta(days=7)  # published a week late
        },
        "VIXCLS": path(18, -3 * nasdaq + rng.normal(0, 0.03, n)),
        "DGS10": {d: round(float(v), 2) for d, v in zip(days, yields, strict=True)},
        "GOLD": path(3500, rng.normal(0, 0.01, n)),
    }
    return series, path(90_000, btc)


def summary(now: datetime = NOW) -> MarketSummary:
    series, btc = world()
    return ca.summarise(series, btc, now, "synthetic", history_days=400)


def stored_world(root: Path) -> ca.CrossAssetStore:
    store = ca.CrossAssetStore(root)
    series, btc = world()
    for name, closes in series.items():
        store.merge(name, closes, "synthetic", replace=True)
    store.merge(ca.BTC_NY, btc, "synthetic", replace=False)
    store.write_summary(summary())
    return store


# --- the fetch: FRED's CSV and the gold chart, from fixtures ----------------------------------

FRED_CSV = "observation_date,DGS10\n2026-12-16,4.90\n2026-12-17,\n2026-12-18,.\n2026-12-19,4.99\n"


def test_fred_csv_skips_days_without_a_value() -> None:
    assert ca.parse_fred(FRED_CSV, "DGS10") == {date(2026, 12, 16): 4.9, date(2026, 12, 19): 4.99}


def test_an_answer_that_is_not_the_series_csv_is_refused() -> None:
    with pytest.raises(ValueError, match="not its CSV"):
        ca.parse_fred("<HTML><HEAD><TITLE>Access Denied</TITLE>", "SP500")


def gold_json(days: list[tuple[datetime, float | None]]) -> str:
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {"exchangeTimezoneName": "America/New_York"},
                        "timestamp": [int(t.timestamp()) for t, _ in days],
                        "indicators": {"quote": [{"close": [c for _, c in days]}]},
                    }
                ],
                "error": None,
            }
        }
    )


def test_gold_bars_are_their_new_york_day_and_today_s_is_left_for_tomorrow() -> None:
    body = gold_json(
        [
            (datetime(2026, 12, 17, 5, 0, tzinfo=UTC), 3734.6),  # 00:00 New York
            (datetime(2026, 12, 18, 5, 0, tzinfo=UTC), None),  # no close: skipped
            (datetime(2026, 12, 19, 14, 30, tzinfo=UTC), 3700.0),  # 09:30 New York
            (datetime(2026, 12, 21, 5, 0, tzinfo=UTC), 3690.0),  # today: still trading
        ]
    )
    assert ca.parse_chart(body, today=date(2026, 12, 21)) == {
        date(2026, 12, 17): 3734.6,
        date(2026, 12, 19): 3700.0,
    }


def test_the_fetch_is_polite_and_retries_a_refusal() -> None:
    """A generic User-Agent (no name, no address), and a 403 is retried after a wait."""
    seen: list[httpx.Request] = []
    waits: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(403, text="Access Denied")
        return httpx.Response(200, text=FRED_CSV)

    fetch = ca.http_fetch(sleep=waits.append, transport=httpx.MockTransport(answer))
    assert ca.fetch_fred(fetch, "DGS10", date(2026, 1, 1))[date(2026, 12, 19)] == 4.99
    assert [r.headers["User-Agent"] for r in seen] == ["Mozilla/5.0", "Mozilla/5.0"]
    assert seen[1].url.params["id"] == "DGS10" and seen[1].url.params["cosd"] == "2026-01-01"
    assert waits == [10.0]


def test_a_refused_series_is_named_and_the_others_go_on(tmp_path: Path) -> None:
    """The daily job with a fake network: FRED answers, gold refuses twice (both passes)."""
    calls: list[str] = []
    pauses: list[float] = []

    def fetch(url: str, query: dict[str, str] | object) -> str:
        assert isinstance(query, dict)
        name = query.get("id", "GOLD")
        calls.append(name)
        if name == "GOLD":
            raise RuntimeError("gave up after 3 attempts (HTTP 403)")
        closes = world()[0][name]
        return f"observation_date,{name}\n" + "".join(f"{d},{v}\n" for d, v in closes.items())

    store = ca.CrossAssetStore(tmp_path)
    btc = world()[1]
    store.merge(ca.BTC_NY, btc, "synthetic", replace=False)
    result = ca.update(store, fetch, NOW, None, None, pause=pauses.append, history_days=400)
    assert calls == [*ca.FRED_IDS, "GOLD", "GOLD"]  # one request a series; gold once more
    assert pauses == [3.0] * 5 + [120.0]
    assert "Gold (COMEX futures): not updated this run (gave up after 3 attempts (HTTP 403))" in (
        result.missing
    )
    assert result.as_of == "2026-12-18"
    assert store.read_summary() == result
    assert store.read("NASDAQ100") == world()[0]["NASDAQ100"]


def yahoo_answer(url: str, query: dict[str, str]) -> str:
    """The fake Yahoo chart for a symbol: the synthetic world's closes, as Yahoo quotes them (the
    ICE dollar at its own level, the 10-year yield in tenths of a point as CBOE's old TNX)."""
    symbol = url.rsplit("/", 1)[-1]
    market = next(m for m in ca.MARKETS if m.yahoo == symbol)
    closes = world()[0][market.id]
    if symbol == "DX-Y.NYB":
        closes = {d: round(v * 0.82, 4) for d, v in closes.items()}
    if symbol == "^TNX":
        closes = {d: v * 10 for d, v in closes.items()}
    first, last = int(query["period1"]), int(query["period2"])
    days = [
        (int(datetime(d.year, d.month, d.day, tzinfo=ca.NEW_YORK).timestamp()), v)
        for d, v in closes.items()
    ]
    days = [(t, v) for t, v in days if first <= t < last]
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "timestamp": [t for t, _ in days],
                        "indicators": {"quote": [{"close": [v for _, v in days]}]},
                    }
                ]
            }
        }
    )


def test_when_fred_times_out_every_series_comes_from_yahoo(tmp_path: Path) -> None:
    """#235's Gherkin: FRED times out for every series, the job runs, every series is updated
    from Yahoo, and the summary (what the page shows) says "Yahoo (fallback)" with the last
    close. Once FRED has failed, the other series go straight to Yahoo."""
    calls: list[str] = []
    pauses: list[float] = []

    def fetch(url: str, query: dict[str, str] | object) -> str:
        assert isinstance(query, dict)
        if url == ca.FRED_URL:
            calls.append(f"FRED {query['id']}")
            raise RuntimeError(f"{url}: gave up after 3 attempts (ReadTimeout)")
        calls.append(url.rsplit("/", 1)[-1])
        return yahoo_answer(url, query)

    store = ca.CrossAssetStore(tmp_path)
    store.merge(ca.BTC_NY, world()[1], "synthetic", replace=False)
    result = ca.update(store, fetch, NOW, None, None, pause=pauses.append, history_days=400)
    assert calls == ["FRED SP500", "^GSPC", "^NDX", "DX-Y.NYB", "^VIX", "^TNX", "GC=F"]
    assert pauses == [3.0] * 6  # polite between every request, no second pass
    assert result.missing == []
    assert result.as_of == "2026-12-18"
    by_id = {s.id: s for s in result.series}
    for market in ca.MARKETS[:-1]:
        s = by_id[market.id]
        assert s.source.startswith(f"Yahoo (fallback) {market.yahoo}"), s.source
        assert s.last_close_day == max(world()[0][market.id]).isoformat()
        assert set(store.sources(market.id).values()) == {s.source}  # per row too
    assert "ICE US Dollar Index, not FRED's broad dollar index" in by_id["DTWEXBGS"].source
    assert by_id["GOLD"].source == "Yahoo Finance GC=F (unofficial)"
    assert store.read("NASDAQ100") == world()[0]["NASDAQ100"]
    assert store.read("DGS10") == pytest.approx(world()[0]["DGS10"])  # back in percent
    assert "Yahoo (fallback) ^GSPC" in ca.text(result)


def test_fred_back_replaces_the_fallback_rows_of_its_window(tmp_path: Path) -> None:
    """A day with FRED down, then a day with FRED back: FRED's closes replace Yahoo's in the
    fetched window, and a Yahoo close FRED lacks is dropped, so the window holds one source (the
    two dollar indices are different levels)."""
    store = ca.CrossAssetStore(tmp_path)
    store.merge(ca.BTC_NY, world()[1], "synthetic", replace=False)

    def fred_down(url: str, query: dict[str, str] | object) -> str:
        assert isinstance(query, dict)
        if url == ca.FRED_URL:
            raise RuntimeError("gave up")
        return yahoo_answer(url, query)

    ca.update(store, fred_down, NOW, None, None, pause=lambda s: None, history_days=400)
    dollar = world()[0]["DTWEXBGS"]
    assert max(store.read("DTWEXBGS")) == max(dollar)

    def fred_up(url: str, query: dict[str, str] | object) -> str:
        assert isinstance(query, dict)
        if url != ca.FRED_URL:
            return yahoo_answer(url, query)
        name = query["id"]
        closes = {d: v for d, v in world()[0][name].items() if d < date(2026, 12, 4)}
        return f"observation_date,{name}\n" + "".join(f"{d},{v}\n" for d, v in closes.items())

    result = ca.update(store, fred_up, NOW, None, None, pause=lambda s: None, history_days=400)
    assert store.read("DTWEXBGS") == {d: v for d, v in dollar.items() if d < date(2026, 12, 4)}
    assert set(store.sources("DTWEXBGS").values()) == {"FRED DTWEXBGS"}
    assert {s.id: s.source for s in result.series}["SP500"] == "FRED SP500"


def test_a_series_neither_fred_nor_yahoo_answers_is_named_with_both_reasons(
    tmp_path: Path,
) -> None:
    def down(url: str, query: object) -> str:
        raise RuntimeError("down")

    result = ca.update(ca.CrossAssetStore(tmp_path), down, NOW, None, None,
                       pause=lambda s: None, history_days=400)  # fmt: skip
    assert "S&P 500: not updated this run (FRED: down; Yahoo ^GSPC: down)" in result.missing
    assert (
        "VIX: not updated this run (FRED: FRED did not answer earlier in this run; "
        "Yahoo ^VIX: down)" in result.missing
    )


# --- BTC's closes from our candles --------------------------------------------------------------


def test_btc_closes_at_the_us_close_and_at_midnight_utc_across_summer_time() -> None:
    """16:00 New York is 20:00 UTC in summer and 21:00 UTC in winter; the close is the last 5 min
    candle's that ended by then. A gap at the close is no price, never an old one."""
    days = [date(2026, 10, 30), date(2026, 11, 2), date(2026, 11, 3)]
    starts, closes = [], []
    for d in days:
        base = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())
        for k in range(288):
            if d == date(2026, 11, 3) and 20 * 12 <= k < 22 * 12:
                continue  # the feed was down around the close
            starts.append(base + 300 * k)
            closes.append(d.day * 1000 + k)
    ny, utc = ca.btc_closes(starts, closes, 300, days)
    assert ny == {date(2026, 10, 30): 30_000 + 239, date(2026, 11, 2): 2000 + 251}
    assert utc == {d: d.day * 1000 + 287 for d in days}


def test_the_live_candle_store_and_the_research_store_both_give_closes(tmp_path: Path) -> None:
    day = date(2026, 12, 18)
    start = datetime(2026, 12, 18, tzinfo=UTC)
    five = timedelta(minutes=5)
    live = [
        Candle(start + k * five, five, 1.0, 1.0, 1.0, 100_000.0 + k, 1.0, 0.0, 1, 0.0)
        for k in range(288)
    ]
    CandleStore(tmp_path / "data").write("BTC-PERPETUAL", live)
    ny, utc = ca.live_btc(tmp_path / "data", day, day)
    assert ny == {day: 100_000.0 + 251} and utc == {day: 100_000.0 + 287}

    rows = [
        {"start": c.start, "open": 1.0, "high": 1.0, "low": 1.0, "close": c.close - 50,
         "volume": 1.0, "buy_volume": None, "sell_volume": None, "trades": None}
        for c in live
    ]  # fmt: skip
    import pyarrow as pa

    ResearchStore(tmp_path / "research").write_table(
        BINANCE_SPOT, five, pa.Table.from_pylist(rows, schema=SCHEMA)
    )
    ny, _ = ca.research_btc(tmp_path / "research", day, day)
    assert ny == {day: 100_000.0 + 251 - 50}


def test_a_stored_btc_close_is_kept_and_a_fred_revision_replaces(tmp_path: Path) -> None:
    store = ca.CrossAssetStore(tmp_path)
    d = date(2026, 12, 18)
    assert store.merge(ca.BTC_NY, {d: 1.0}, "binance", replace=False) == 1
    assert store.merge(ca.BTC_NY, {d: 2.0}, "deribit", replace=False) == 0
    assert store.read(ca.BTC_NY) == {d: 1.0} and store.sources(ca.BTC_NY) == {d: "binance"}
    store.merge("SP500", {d: 6000.0}, "FRED SP500", replace=True)
    assert store.merge("SP500", {d: 6001.0}, "FRED SP500", replace=True) == 1
    assert store.read("SP500") == {d: 6001.0}


# --- the measures ---------------------------------------------------------------------------------


def test_the_rolling_correlation_and_beta_are_pearson_and_cov_over_var() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(0, 1, 60)
    y = 0.5 * x + rng.normal(0, 1, 60)
    corr = ca.rolling(y, x, 30, "corr")
    beta = ca.rolling(y, x, 30, "beta")
    assert math.isnan(corr[22]) and math.isfinite(corr[23])  # 24 of 30 needed
    assert corr[59] == pytest.approx(np.corrcoef(y[30:], x[30:])[0, 1])
    assert beta[59] == pytest.approx(np.cov(y[30:], x[30:])[0, 1] / np.var(x[30:], ddof=1))
    gappy = x.copy()
    gappy[40:47] = np.nan  # 7 of 30 missing: 23 < 24 present
    assert math.isnan(ca.rolling(y, gappy, 30, "corr")[59])
    gappy[40] = 1.0  # 24 present: enough
    assert math.isfinite(ca.rolling(y, gappy, 30, "corr")[59])


def test_a_move_is_from_the_previous_trading_day_and_a_yield_moves_in_points() -> None:
    days = [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)]
    closes = {days[0]: 100.0, days[2]: 110.0}
    assert np.isnan(ca.moves(closes, days, "log")).all()  # the 17th is missing: no move spans it
    yields = {days[0]: 4.9, days[1]: 4.99, days[2]: 4.8}
    assert ca.moves(yields, days, "change")[1:] == pytest.approx([0.09, -0.19])


def test_crosses_and_two_week_jumps_are_flagged() -> None:
    days = us_days(date(2026, 11, 2), date(2026, 12, 18))
    corr = np.array([0.7] * 10 + [0.6, 0.45, 0.3, 0.3] + [0.3] * 10 + [-0.55] + [-0.55] * 9)
    days = days[: len(corr)]
    found = ca.flags(days, corr)
    assert [(f.day, f.kind, f.corr_30, f.change) for f in found] == [
        (days[11].isoformat(), "cross", 0.45, None),
        (days[12].isoformat(), "jump", 0.3, -0.4),  # the first day of the run, once
        (days[24].isoformat(), "cross", -0.55, None),
        (days[24].isoformat(), "jump", -0.55, -0.85),
    ]
    assert "crossed below +0.5" in found[0].text and "crossed below -0.5" in found[2].text


def test_the_regime_is_set_by_the_30_day_correlation_with_the_nasdaq() -> None:
    assert [ca.regime_of(c) for c in (0.5, 0.49, -0.49, -0.5, None)] == [
        "coupled",
        "decoupled",
        "decoupled",
        "inverse",
        None,
    ]


def test_the_synthetic_world_s_summary() -> None:
    """Coupled until mid-November, then decoupled: the flag lands in the week of the 14th."""
    s = summary()
    assert s.as_of == "2026-12-18"
    nasdaq = next(x for x in s.series if x.id == "NASDAQ100")
    assert nasdaq.day == "2026-12-18" and nasdaq.corr_30 is not None and nasdaq.corr_30 < 0.5
    assert nasdaq.corr_90 is not None and nasdaq.corr_90 > nasdaq.corr_30
    assert s.regime == "decoupled"
    assert s.regime_since is not None and "2026-12-01" <= s.regime_since <= "2026-12-18"
    dollar = next(x for x in s.series if x.id == "DTWEXBGS")
    assert dollar.day == "2026-12-11"  # its own last close: published a week late
    july = next(p for p in nasdaq.points if p.day == "2026-08-03")
    assert july.corr_30 is not None and july.corr_30 > 0.8
    crash = next(m for m in s.big_moves.moves if m.day == "2026-12-15")
    assert (crash.nasdaq_pct, crash.btc_pct) == (-3.0, -5.0)
    assert s.big_moves.btc_median_down_pct is not None
    assert any(f.kind == "cross" and "2026-12-14" <= f.day <= "2026-12-18" for f in s.flags)
    assert s.missing == []
    assert s.beta_90 is not None and s.beta_90 > 1.0  # BTC moved 1.5 x the Nasdaq-100 then


def test_staleness_counts_us_trading_days_that_have_closed() -> None:
    friday = date(2026, 12, 18)
    assert ca.us_trading_days_since(friday, NOW) == 0  # Sunday night in New York
    monday_close = datetime(2026, 12, 21, 21, 1, tzinfo=UTC)  # 16:01 New York
    assert ca.us_trading_days_since(friday, monday_close) == 1
    # 21, 22, 23, 24 (the 25th is Christmas), the 28th not closed yet
    assert ca.us_trading_days_since(friday, datetime(2026, 12, 28, 15, tzinfo=UTC)) == 4


# --- what the monitor and the analyst read --------------------------------------------------------


def client(store: ca.CrossAssetStore | None, now: datetime = NOW) -> TestClient:
    market = Market("BTC", candles(20, end=now), started=now)
    service = MarketService(market, quiet, clock=Clock(now))
    return TestClient(create_app(service, markets=store))


def test_the_api_answers_the_summary_and_says_when_it_is_stale(tmp_path: Path) -> None:
    store = stored_world(tmp_path)
    with client(store) as c:
        fresh = c.get("/api/research/markets").json()
    assert fresh["found"] is True and fresh["stale"] is False and fresh["trading_days_old"] == 0
    assert fresh["summary"]["as_of"] == "2026-12-18"
    with client(store, datetime(2026, 12, 28, 22, tzinfo=UTC)) as c:
        old = c.get("/api/research/markets").json()
    assert old["stale"] is True and old["trading_days_old"] == 5
    with client(None) as c:
        assert c.get("/api/research/markets").json() == {
            "found": False,
            "summary": None,
            "trading_days_old": None,
            "stale": False,
            "problem": None,
        }
    store.summary_path.write_text("{broken")
    with client(store) as c:
        broken = c.get("/api/research/markets").json()
    assert broken["found"] is False and "unreadable" in broken["problem"]


def test_the_week_s_report_states_the_regime_and_the_week_s_flags(tmp_path: Path) -> None:
    """Gherkin: the weekly report states the current regime and any flag in the week."""
    store = stored_world(tmp_path / "research")
    roots = analyst_cli.Roots(
        tmp_path, tmp_path, tmp_path, tmp_path, research=tmp_path / "research"
    )
    assert analyst_cli.markets("day", date(2026, 12, 20), roots, NOW) is None
    week = analyst_cli.markets("week", date(2026, 12, 20), roots, NOW)
    assert week is not None and week.regime == "decoupled" and not week.stale
    assert week.flags and all("2026-12-14" <= f.day <= "2026-12-20" for f in week.flags)
    assert [m.day for m in week.big_moves] == ["2026-12-15"]
    assert all(s.points == [] for s in week.series)
    assert store.read_summary() is not None

    fixture_week(tmp_path)
    stats = analyst_week(tmp_path, tmp_path / "studies")
    narrative = statistics_only("no model asked")
    text = markdown(build_report(stats, narrative, NOW, markets=week))
    assert "## BTC and markets" in text
    assert "As of the US close of 2026-12-18: regime **decoupled** since" in text
    assert "Flags in the week:" in text and "crossed below +0.5" in text
    assert "- 2026-12-15: Nasdaq-100 -3.0 %, BTC -5.0 %" in text
    assert "| Nasdaq-100 |" in text


def test_without_a_summary_the_week_says_so(tmp_path: Path) -> None:
    section = ca.week_section(ca.CrossAssetStore(tmp_path), date(2026, 12, 14), LAST, NOW)
    assert section.as_of is None and section.stale
    assert "run `adl-research markets`" in section.missing[0]


def test_the_page_s_fixture_is_what_the_server_sends(tmp_path: Path) -> None:
    """`frontend/src/lib/markets.fixture.json` (the page's tests) is this world as the server
    answers it, and the week's section. `ADL_WRITE_FIXTURES=1` writes it again."""
    store = stored_world(tmp_path)
    with client(store) as c:
        answer = c.get("/api/research/markets").json()
    week = ca.week_section(store, date(2026, 12, 14), date(2026, 12, 20), NOW)
    answers = {"markets": answer, "week": json.loads(week.model_dump_json())}
    if os.environ.get("ADL_WRITE_FIXTURES"):
        PAGE_FIXTURE.write_text(json.dumps(answers, ensure_ascii=False) + "\n")
    assert json.loads(PAGE_FIXTURE.read_text()) == answers


# --- the command and read only --------------------------------------------------------------------


def test_the_markets_command_writes_only_cross_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    series, btc = world()

    def fetch(url: str, query: object) -> str:
        assert isinstance(query, dict)
        name = query.get("id")
        if name is None:
            return gold_json([])
        return f"observation_date,{name}\n" + "".join(f"{d},{v}\n" for d, v in series[name].items())

    monkeypatch.setattr(ca, "http_fetch", lambda: fetch)
    monkeypatch.setattr(ca.time, "sleep", lambda s: None)
    ca.CrossAssetStore(tmp_path).merge(ca.BTC_NY, btc, "synthetic", replace=False)
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    assert research_main(["--root", str(tmp_path), "markets", "--no-research-btc"]) == 0
    out = capsys.readouterr().out
    assert "BTC and markets, as of 2026-12-18" in out and "Nasdaq-100" in out
    written = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    assert written and all(p.is_relative_to(tmp_path / "cross_asset") for p in written)


def test_nothing_in_the_bot_the_shadow_or_trading_reads_it() -> None:
    """#217 is read only: no module of the bot, the shadow, `trading/` or `execution/` imports
    the markets module, directly or through what it imports."""
    packages = ("trading", "bot", "shadow", "execution")
    modules = [
        "agentic_daytrade_lab." + ".".join(p.relative_to(SRC).with_suffix("").parts)
        for folder in packages
        for p in sorted((SRC / folder).rglob("*.py"))
    ]
    for path in (SRC / folder for folder in packages):
        for file in path.rglob("*.py"):
            assert "cross_asset" not in file.read_text(), file
    code = (
        "import importlib, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module(name.removesuffix('.__init__'))\n"
        "print('agentic_daytrade_lab.research.cross_asset' in sys.modules)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=SRC.parents[1]
    )
    assert out.stdout.strip() == "False"
