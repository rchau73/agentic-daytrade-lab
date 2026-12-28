""" "I'd take this" (#203): the owner's cases, the API that keeps them, and what the analyst
finds about them.

The history is made by hand: 12 UTC days (2026-12-01 to 12) of Deribit 30 s bars that open at
45,000, drift down to 44,500 by 03:02:30, hover above it, and at 03:08:30 a bar wicks to 44,470
(through the day's low so far, 44,500) and closes at 44,540: a sweep, reclaimed on the bar. Then
the price rallies to 44,900 by 04:08. DVOL is 45 each night (sigma 45 / sqrt(365) = 2.355 %).
So a long tagged on that bar finds the same moment on the other days, and its plan (stop beyond
the wick, widened to 25 bp; target 44,800) wins there.
"""

import dataclasses
import itertools
import json
import math
import os
import stat
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
import yaml
from fastapi.testclient import TestClient

from agentic_daytrade_lab.analyst import case_study
from agentic_daytrade_lab.analyst import cli as analyst_cli
from agentic_daytrade_lab.analyst.case_study import (
    LONG,
    Roots,
    features,
    study_cases,
)
from agentic_daytrade_lab.analyst.report import ReportStore, markdown
from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.case_store import CaseStore, cases_dir
from agentic_daytrade_lab.monitor.cases import CasesPage
from agentic_daytrade_lab.monitor.manual import ManualPage
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import CaseData
from agentic_daytrade_lab.research.store import DERIBIT_PERP, SCHEMA, Bars, ResearchStore
from tests.test_monitor import Clock, candles, quiet
from tests.test_monitor_settings import wall_row

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src" / "agentic_daytrade_lab"
PAGE_FIXTURE = REPO / "frontend" / "src" / "lib" / "cases.fixture.json"
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
THIRTY_S = timedelta(seconds=30)
FIRST_DAY = date(2026, 12, 1)
DAYS = 12
SWEEP_BAR = 377  # 03:08:30 UTC
OPEN = 45_000.0


@pytest.fixture(autouse=True)
def no_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("ADL_CASES_DIR", raising=False)
    yield


# --- the hand-made history ------------------------------------------------------------------------


def day_rows(seed: int) -> list[tuple[float, float, float, float, float, float]]:
    """(open, high, low, close, volume USD, buy volume USD) for the 2,880 bars of one day."""
    rng = np.random.default_rng(seed)
    rows: list[tuple[float, float, float, float, float, float]] = []
    price = OPEN
    for i in range(2880):
        o = price
        if i < 360:  # 00:00-03:00: quiet, a little above the open
            c = OPEN + 20 + float(rng.normal(0, 2.0))
        elif i < 366:  # the drop to 44,500
            c = OPEN - (i - 359) * (500 / 6)
        elif i < SWEEP_BAR:  # hovering above the low
            c = 44_530 + float(rng.normal(0, 3.0))
        elif i == SWEEP_BAR:
            rows.append((o, 44_545.0, 44_470.0, 44_540.0, 4e6, 2.8e6))
            price = 44_540.0
            continue
        elif i < SWEEP_BAR + 120:  # the rally to 44,900
            c = 44_540 + (i - SWEEP_BAR) * 3.0
        else:
            c = 44_900 + float(rng.normal(0, 2.0))
        h = max(o, c) + 2.0
        lo = min(o, c) - 2.0
        if 366 <= i < SWEEP_BAR:
            lo = max(lo, 44_505.0)
        if i == 365:
            lo = 44_500.0
        rows.append((o, h, lo, c, 1e6, 5e5))
        price = c
    return rows


def write_history(root: Path, days: int = DAYS) -> ResearchStore:
    store = ResearchStore(root)
    starts, cols = [], [[] for _ in range(6)]  # type: ignore[var-annotated]
    for d in range(days):
        day = datetime.combine(FIRST_DAY + timedelta(days=d), datetime.min.time(), UTC)
        for i, row in enumerate(day_rows(d)):
            starts.append(day + i * THIRTY_S)
            for k, value in enumerate(row):
                cols[k].append(value)
    o, h, lo, c, v, buy = cols
    table = pa.Table.from_arrays(
        [
            pa.array(starts, pa.timestamp("ms", tz="UTC")),
            pa.array(o, pa.float64()),
            pa.array(h, pa.float64()),
            pa.array(lo, pa.float64()),
            pa.array(c, pa.float64()),
            pa.array(v, pa.float64()),
            pa.array(buy, pa.float64()),
            pa.array([vv - bb for vv, bb in zip(v, buy, strict=True)], pa.float64()),
            pa.array([10] * len(starts), pa.int64()),
        ],
        schema=SCHEMA,
    )
    store.write_table(DERIBIT_PERP, THIRTY_S, table)
    hours = [
        int(datetime.combine(FIRST_DAY + timedelta(days=d), datetime.min.time(), UTC).timestamp())
        * 1000
        - 3_600_000
        for d in range(days + 10)
    ]
    store.write_dvol([(t, 45.0, 45.0, 45.0, 45.0) for t in hours], "BTC")
    return store


def sweep_time(day: int) -> datetime:
    return datetime.combine(FIRST_DAY + timedelta(days=day), datetime.min.time(), UTC) + (
        SWEEP_BAR * THIRTY_S
    )


def a_case(day: int, case_id: str = "c-1", **change: Any) -> CaseData:
    fields: dict[str, Any] = {
        "id": case_id,
        "tf": "30s",
        "candle": sweep_time(day),
        "side": "long",
        "entry": 44_540.0,
        "stop": 44_469.5,
        "target": 44_800.0,
        "note": "the sweep of the day's low, reclaimed at once",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return CaseData(**{**fields, **change})


@pytest.fixture(scope="module")
def history(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("research")
    write_history(root)
    return root


def roots(data: Path, research: Path) -> Roots:
    return Roots(data=data, journal=data, research=research)


# --- the API -------------------------------------------------------------------------------------

GHERKIN = {
    "tf": "30s",
    "candle": "2026-12-20T03:08:30.000Z",
    "side": "long",
    "entry": 46_250.0,
    "stop": 46_129.0,
    "target": 46_666.5,
    "note": "exactly the type of market condition I want to catch",
}


def client_for(root: Path) -> TestClient:
    """The monitor with the cases, its writes behind the manual desk's guard (#370): the
    client sends the page's token and Origin, as the page does (`tests/test_write_guard.py`
    covers the refusals)."""
    market = Market("BTC", candles(20, end=NOW), started=NOW)
    manual = ManualPage(Channel(root / "bot", "BTC"), "BTC")
    service = MarketService(market, quiet, clock=Clock(NOW), manual=manual)
    page = CasesPage(CaseStore(cases_dir(root)), "BTC")
    client = TestClient(create_app(service, cases=page), base_url="http://127.0.0.1:8000")
    token = client.get("/api/manual/session").json()["token"]
    client.headers.update({"Origin": "http://127.0.0.1:8000", "X-ADL-Token": token})
    return client


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_the_owner_tags_a_candle_and_it_is_saved_and_listed(tmp_path: Path) -> None:
    """Gherkin: the owner tags 2026-12-20 03:08:30 UTC as long with a note: the case is saved
    and listed (the ★ on the charts: `frontend/src/lib/cases.test.ts` and the browser test)."""
    with client_for(tmp_path) as client:
        assert client.get("/api/cases").json() == {
            "asset": "BTC",
            "cases": [],
            "writable": True,
            "problem": None,
        }
        saved = client.post("/api/cases", json=GHERKIN)
        assert saved.status_code == 201
        case = saved.json()
        assert case["id"].startswith("c-20261220-120000-")
        assert {k: case[k] for k in GHERKIN} == GHERKIN
        listed = client.get("/api/cases").json()
        assert [c["id"] for c in listed["cases"]] == [case["id"]]
    on_disk = json.loads((tmp_path / "cases" / "cases.json").read_text())
    assert on_disk["version"] == 1 and on_disk["cases"][0]["note"] == GHERKIN["note"]


def test_edit_and_delete_a_case(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        first = client.post("/api/cases", json=GHERKIN).json()
        other = client.post("/api/cases", json={**GHERKIN, "candle": "2026-12-20T02:00:00Z"})
        changed = client.put(
            f"/api/cases/{first['id']}", json={**GHERKIN, "side": "long", "note": "  better  "}
        ).json()
        assert changed["note"] == "better" and changed["created_at"] == first["created_at"]
        listed = client.get("/api/cases").json()["cases"]
        assert [c["id"] for c in listed] == [first["id"], other.json()["id"]]  # newest candle first
        assert client.delete(f"/api/cases/{first['id']}").status_code == 204
        assert [c["id"] for c in client.get("/api/cases").json()["cases"]] == [other.json()["id"]]
        assert client.delete(f"/api/cases/{first['id']}").status_code == 404
        assert client.put("/api/cases/nope", json=GHERKIN).status_code == 404
        assert client.delete("/api/cases/..%2F..%2Fetc").status_code == 404


@pytest.mark.parametrize(
    ("change", "field", "words"),
    [
        ({"stop": 46_300.0}, "stop", "a long's stop is below its entry"),
        ({"side": "short"}, "stop", "a short's stop is above its entry"),
        ({"target": 46_000.0}, "target", "a long's target is above its entry"),
        ({"candle": "2026-12-20T03:08:10Z"}, "candle", "not the start of a 30s candle"),
        ({"tf": "5m"}, "candle", "not the start of a 5m candle"),
        ({"candle": "2026-12-21T03:08:30Z"}, "candle", "a candle in the future"),
        ({"entry": -1.0}, "entry", "a price above 0"),
        ({"note": "x" * 501}, "note", "at most 500 characters"),
        (
            {"entry": None, "stop": 46_700.0, "target": 46_600.0},
            "target",
            "the target is on the stop's side",
        ),
    ],
)
def test_a_bad_case_is_refused_and_nothing_is_written(
    tmp_path: Path, change: dict[str, Any], field: str, words: str
) -> None:
    with client_for(tmp_path) as client:
        refused = client.post("/api/cases", json={**GHERKIN, **change})
        assert refused.status_code == 422
        detail = refused.json()["detail"]
        assert detail["message"].startswith("Refused, nothing was written")
        assert {"field": field, "message": words} in detail["problems"]
    assert not (tmp_path / "cases" / "cases.json").exists()


@pytest.mark.parametrize(
    "body",
    [
        {**GHERKIN, "path": "/etc/passwd"},  # any other key
        {**GHERKIN, "side": "up"},
        {**GHERKIN, "tf": "1m"},
        {k: v for k, v in GHERKIN.items() if k != "side"},
    ],
)
def test_the_body_is_the_case_and_nothing_else(tmp_path: Path, body: dict[str, Any]) -> None:
    with client_for(tmp_path) as client:
        assert client.post("/api/cases", json=body).status_code == 422
    assert not (tmp_path / "cases").exists() or not any((tmp_path / "cases").iterdir())


def test_not_a_number_is_refused(tmp_path: Path) -> None:
    text = json.dumps({**GHERKIN, "entry": math.nan})  # NaN: Python's json writes it
    with client_for(tmp_path) as client:
        sent = client.post("/api/cases", content=text, headers={"content-type": "application/json"})
        assert sent.status_code == 422


def test_a_read_only_folder_refuses_and_says_so(tmp_path: Path) -> None:
    folder = tmp_path / "cases"
    folder.mkdir()
    folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("running as a user that writes anywhere")
        with client_for(tmp_path) as client:
            assert client.get("/api/cases").json()["writable"] is False
            assert client.post("/api/cases", json=GHERKIN).status_code == 409
    finally:
        folder.chmod(stat.S_IRWXU)


def test_a_broken_journal_is_named_not_fatal(tmp_path: Path) -> None:
    (tmp_path / "cases").mkdir()
    (tmp_path / "cases" / "cases.json").write_text("{broken")
    with client_for(tmp_path) as client:
        listed = client.get("/api/cases").json()
        assert listed["cases"] == [] and "not a cases journal" in listed["problem"]
        assert client.post("/api/cases", json=GHERKIN).status_code == 409


def test_the_cases_folder_follows_adl_cases_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ADL_CASES_DIR", str(tmp_path / "volume"))
    assert cases_dir(tmp_path / "data") == tmp_path / "volume"


# --- a case never changes the bot -----------------------------------------------------------------


def test_a_case_never_changes_the_bot(tmp_path: Path) -> None:
    """Saving a case writes only `cases/cases.json`: the journal, the data and the settings are
    byte for byte as they were. The bot imports nothing of the cases, and in the stack it does
    not even mount their volume."""
    (tmp_path / "journal" / "BTC").mkdir(parents=True)
    (tmp_path / "journal" / "BTC" / "2026-12-20.jsonl").write_text('{"event": "bot"}\n')
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings" / "wall_ranges.json").write_text("{}")
    before = snapshot(tmp_path)
    with client_for(tmp_path) as client:
        case = client.post("/api/cases", json=GHERKIN).json()
        client.put(f"/api/cases/{case['id']}", json={**GHERKIN, "note": "changed"})
    after = snapshot(tmp_path)
    assert {k: v for k, v in after.items() if k in before} == before
    assert sorted(set(after) - set(before)) == ["cases/cases.json"]
    for package in ("bot", "trading", "execution", "shadow"):
        for path in (SRC / package).rglob("*.py"):
            text = path.read_text()
            assert "case_store" not in text and "monitor.cases" not in text, path
    compose = yaml.safe_load((REPO / "compose.yaml").read_text())
    assert not any(v.startswith("cases:") for v in compose["services"]["bot"]["volumes"])


# --- the features, at the moment and never after --------------------------------------------------


def walk(n: int, seed: int) -> Bars:
    rng = np.random.default_rng(seed)
    start = int(datetime(2026, 12, 14, 22, tzinfo=UTC).timestamp())  # across a UTC midnight
    c = 45_000 + np.cumsum(rng.normal(0, 8.0, n))
    o = np.r_[45_000.0, c[:-1]]
    h = np.maximum(o, c) + rng.uniform(0, 6, n)
    lo = np.minimum(o, c) - rng.uniform(0, 6, n)
    v = rng.lognormal(13, 0.5, n)
    buy = v * rng.uniform(0.2, 0.8, n)
    t = np.arange(n, dtype=np.int64) * 30 + start
    return Bars(THIRTY_S, t, o, h, lo, c, v, buy, v - buy)


@pytest.mark.parametrize("side", [1, -1])
def test_no_look_ahead_the_features_at_a_bar_ignore_the_bars_after(side: int) -> None:
    """Cut the bars after a moment: every feature at that moment is the same as with the whole
    series, at every moment tried (before, across and after midnight)."""
    bars = walk(1500, seed=7)
    sigma = {date(2026, 12, 14): 2.0, date(2026, 12, 15): 2.4}
    whole = features(bars, side, sigma, usd=True)
    for k in (30, 239, 240, 250, 400, 777, 1001, 1499):
        cut = features(bars.slice(0, k + 1), side, sigma, usd=True)
        for name in whole.__dataclass_fields__:
            a = np.asarray(getattr(whole, name))[k]
            b = np.asarray(getattr(cut, name))[k]
            assert (a == b) or (isinstance(a, float) and math.isnan(a) and math.isnan(b)), (k, name)


def test_the_planted_sweep_reads_as_built(history: Path) -> None:
    bars = ResearchStore(history).load(DERIBIT_PERP, THIRTY_S)
    f = features(bars, LONG, {d: 45 / math.sqrt(365) for d in [FIRST_DAY]}, usd=True)
    i = SWEEP_BAR
    assert f.day_open[i] == OPEN
    assert f.sweep_kind[i] == 2 and f.sweep_level[i] == 44_500.0  # the day's low so far
    assert round(float(f.sweep_depth_bp[i]), 2) == round(30 / 44_500 * 1e4, 2)
    assert f.reclaim_bars[i] == 0
    assert round(float(f.from_open_pct[i]), 4) == round((44_540 / OPEN - 1) * 100, 4)
    assert round(float(f.from_open_sigma[i]), 4) == round(
        (44_540 / OPEN - 1) * 100 / (45 / math.sqrt(365)), 4
    )
    # 9 bars of 0.5 M buy of 1 M, then 2.8 M of 4 M: buy share 7.3 / 13 = 56.2 %
    assert round(float(f.buy_share[i]) * 100, 1) == 56.2
    assert f.session[i] == 0  # Asia
    assert f.sweep_kind[i - 1] == 0  # the bar before had no sweep


# --- the analyst's study -------------------------------------------------------------------------


def test_a_case_s_report_lists_its_features_and_its_similar_moments(
    history: Path, tmp_path: Path
) -> None:
    """Gherkin: given a case, the analyst's next report lists its features and the similar
    historical moments with their replayed results and counts."""
    store = CaseStore(tmp_path / "cases")
    store._write([a_case(day=11)])
    report = analyst_cli.run_report(
        "day",
        date(2026, 12, 19),
        analyst_cli.Roots(
            tmp_path, tmp_path, tmp_path, tmp_path / "none", tmp_path / "cases", history
        ),
        "BTC",
        NOW,
        None,
    )
    assert report.cases is not None
    study = report.cases.studies[0]
    f = study.features
    assert f is not None
    assert f.source == "Deribit 30 s (research store)"
    assert f.moment == sweep_time(11) + THIRTY_S
    assert (f.sweep_kind, f.sweep_level, f.reclaim_bars) == ("the day's low", 44_500.0, 0)
    assert f.sigma_pct == round(45 / math.sqrt(365), 3)
    assert f.session == "Asia" and f.bot == "no journal that day"
    assert study.pattern == "long · -1 to 0 sigma from the open · after a sweep"
    plan = study.plan
    assert plan is not None
    assert (plan.stop_bp_case, plan.stop_bp) == (15.8, 25.0)
    assert plan.notes == ["stop widened to the 25 bp minimum"]
    assert plan.target_r == round(260 / (44_540 * 0.0025), 2)
    # the same moment on each of the other 11 days is among the nearest, and wins there
    planted = {sweep_time(d) + THIRTY_S for d in range(11)}
    found = {m.time: m for m in study.moments}
    assert planted <= set(found)
    assert all(found[t].r is not None and found[t].r > 0 for t in planted)
    assert all(found[t].exit == "target" for t in planted)
    nearest = sorted(study.moments, key=lambda m: m.distance)[:11]
    assert {m.time for m in nearest} == planted
    by_key = {r.key: r for r in study.results}
    everything = by_key["all"]
    assert everything.count == len(study.moments) == len(found)
    assert (
        everything.count == by_key["older half"].count + by_key["newer half (out of sample)"].count
    )
    assert everything.fees_r is not None and everything.fees_r > 0  # fees in R
    assert by_key["Deribit 30 s"].count == everything.count
    assert study.candidates >= len(study.moments)
    # the moments are 30 minutes apart, none within 12 h of the case
    times = sorted(found)
    assert all((b - a).total_seconds() >= 1800 for a, b in itertools.pairwise(times))
    assert all(abs((t - f.moment).total_seconds()) > 12 * 3600 for t in times)
    text = markdown(report)
    assert "## My cases" in text and "Similar moments:" in text and "| all |" in text
    saved = ReportStore(tmp_path).read("2026-12-19")
    assert saved is not None and saved.cases == report.cases
    assert ReportStore(tmp_path).list().reports[0].cases == 1


def test_ten_cases_of_one_pattern_propose_a_shadow_hypothesis(history: Path) -> None:
    nine = [a_case(day=d, case_id=f"c-{d}") for d in range(9)]
    few = study_cases(nine, roots(history, history), "BTC")
    assert few.hypotheses == []
    ten = [*nine, a_case(day=9, case_id="c-9")]
    found = study_cases(ten, roots(history, history), "BTC")
    assert len(found.hypotheses) == 1
    hypothesis = found.hypotheses[0]
    assert hypothesis.pattern == "long · -1 to 0 sigma from the open · after a sweep"
    assert hypothesis.cases == [f"c-{d}" for d in range(10)]
    assert "needs the owner's approval" in hypothesis.proposal
    assert hypothesis.result.count > 0


def test_the_live_store_is_read_first_for_the_case(history: Path, tmp_path: Path) -> None:
    """A case of today: its bars come from the recorders' 30 s candles (the research store ends
    before), the sigma from DVOL when the day's sigma was not recorded."""
    day = datetime(2026, 12, 20, tzinfo=UTC)
    rows = day_rows(99)[: SWEEP_BAR + 1]
    CandleStore(tmp_path).write(
        "BTC-PERPETUAL",
        [
            Candle(day + i * THIRTY_S, THIRTY_S, o, h, lo, c, b, v - b, 10)
            for i, (o, h, lo, c, v, b) in enumerate(rows)
        ],
    )
    WallStore(tmp_path).append(wall_row(day + timedelta(hours=3)))  # recorded at 03:00
    later = dataclasses.replace(wall_row(day + timedelta(hours=4)), regime="negative")
    WallStore(tmp_path).append(later)  # after the moment: never read
    case = a_case(day=0, candle=day + SWEEP_BAR * THIRTY_S)
    study = study_cases([case], roots(tmp_path, history), "BTC").studies[0]
    assert study.features is not None
    assert study.features.source == "Deribit 30 s (recorded)"
    # the walls known then, around the case's price (44,540): any rank, either side
    assert (study.features.regime, study.features.wall_below, study.features.wall_above) == (
        "positive",
        44_000.0,
        45_000.0,
    )
    assert study.features.sweep_kind == "the day's low"
    assert study.features.candle_delta_btc == round((2.8e6 - 1.2e6) / 44_540, 3)
    assert len(study.moments) > 0


def test_no_research_store_says_so(tmp_path: Path) -> None:
    study = study_cases([a_case(day=0)], roots(tmp_path, tmp_path / "none"), "BTC")
    assert study.pools == []
    assert any("no history" in m for m in study.missing)
    assert study.studies[0].features is None  # no bars for the case either


def test_the_analyst_reads_the_cases_and_writes_only_its_report(
    history: Path, tmp_path: Path
) -> None:
    CaseStore(tmp_path / "cases")._write([a_case(day=11)])
    before = snapshot(tmp_path)
    analyst_cli.run_report(
        "day",
        date(2026, 12, 19),
        analyst_cli.Roots(
            tmp_path, tmp_path, tmp_path, tmp_path / "none", tmp_path / "cases", history
        ),
        "BTC",
        NOW,
        None,
    )
    after = snapshot(tmp_path)
    assert {k: v for k, v in after.items() if k in before} == before
    assert sorted(set(after) - set(before)) == [
        "reports/analyst/2026-12-19.json",
        "reports/analyst/2026-12-19.md",
    ]
    assert "monitor.cases " not in (SRC / "analyst" / "cli.py").read_text()  # no routes, no writes
    assert case_study.MIN_CASES == 10


# --- the page's fixture ---------------------------------------------------------------------------


def test_the_page_s_fixture_is_what_the_server_sends(history: Path, tmp_path: Path) -> None:
    """`frontend/src/lib/cases.fixture.json` (the page's Vitest and Playwright tests): the
    Gherkin case as `GET /api/cases` answers it, and a report that studied a case of the
    hand-made history. `ADL_WRITE_FIXTURES=1` writes it again."""
    with client_for(tmp_path) as client:
        saved = client.post("/api/cases", json=GHERKIN).json()
        listed = client.get("/api/cases").json()
    store = CaseStore(tmp_path / "studied")
    store._write([a_case(day=11, case_id="c-20261212-030900-0001")])
    report = analyst_cli.run_report(
        "day",
        date(2026, 12, 19),
        analyst_cli.Roots(
            tmp_path, tmp_path, tmp_path, tmp_path / "none", tmp_path / "studied", history
        ),
        "BTC",
        NOW,
        None,
    )
    answers = {
        "list": {**listed, "cases": [{**listed["cases"][0], "id": "c-20261220-120000-0001"}]},
        "saved": {**saved, "id": "c-20261220-120000-0001"},
        "report": json.loads(report.model_dump_json().replace(str(tmp_path), "<tmp>")),
    }
    if os.environ.get("ADL_WRITE_FIXTURES"):
        PAGE_FIXTURE.write_text(json.dumps(answers, ensure_ascii=False) + "\n")
    assert json.loads(PAGE_FIXTURE.read_text()) == answers
