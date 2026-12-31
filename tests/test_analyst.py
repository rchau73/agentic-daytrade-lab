"""The AI analyst (#180): statistics on a fixture week against hand-computed values, the number
check, the statistics-only fallback, the report files, the schedule, the API and read-only.

The fixture week is Monday 2026-12-14 to Sunday 2026-12-20 (UTC), all at round prices so the
results can be checked by hand (an inverse perpetual: a fill of A USD at P is A/P BTC):

- 101, live, wall range, Mon 14 03:00 (Asia), positive gamma: buy 10,000 @ 50,000, stop
  49,500; X1 5,000 @ 50,500, then the break-even stop 5,000 @ 50,000.
- 102, live, wall range, Wed 16 15:00 (US), negative: sell 10,000 @ 50,000, stop 50,500 hit.
- 103, live, continuation, Thu 17 10:00 (Europe), positive: buy 10,000 @ 50,000, stop 49,000;
  X4 7,500 @ 51,000, the runner 2,500 @ 52,000.
- D-1, shadow, defended level, Sat 19 02:00 (Asia), positive: stopped, -1 R, -0.0002 BTC.
- D-2, shadow, defended level, Sun 20 14:00 (US), negative: a partial +1 R +0.0002 BTC, the
  runner +1.5 R +0.0003 BTC.
- 90, live, wall range, Tue 8 15:00 (US), the week before: buy 10,000 @ 50,000, stopped at
  49,500.

By hand:
- 101: 5,000 x (1/50,000 - 1/50,500) = 1/1,010 = 0.00099010 BTC; risk 10,000 x (1/49,500 -
  1/50,000) = 1/495; R = 495/1,010 = 0.49010. The break-even stop made 0.
- 102: -10,000 x (1/50,000 - 1/50,500) = -1/505 = -0.00198020 BTC; risk the same: R = -1.
- 103: 7,500 x (1/50,000 - 1/51,000) = 1/340 = 0.00294118; runner 2,500 x (1/50,000 - 1/52,000)
  = 1/520 = 0.00192308; total 0.00486425; risk 10,000 x (1/49,000 - 1/50,000) = 1/245; R =
  245 x 0.00486425 = 1.19174.
- Live: 3 trades, 2 wins, 66.7 %; expectancy (0.49010 - 1 + 1.19174) / 3 = 0.227 R and
  (0.00099010 - 0.00198020 + 0.00486425) / 3 = 0.00129138 BTC; the stops cost -0.00198020 over 2
  fills; the runner earned 0.00192308.
- Shadow: 2 trades, 1 win, 50 %; expectancy 0.75 R and 0.00015 BTC; MAE 0.6 R, MFE 1.75 R.
- The week before: trade 90, -1 R, so the live expectancy rose by 1.227 R.

The week's fills say the exchange charged a fee of 0, so the figures above are by hand; the fees
(#215: the exchange's, or estimated at the taker rate) are tested on their own.
"""

import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from agentic_daytrade_lab.analyst import cli as analyst_cli
from agentic_daytrade_lab.analyst.narrative import check_numbers, write_narrative
from agentic_daytrade_lab.analyst.report import ReportStore, build_report, markdown
from agentic_daytrade_lab.analyst.stats import statistics
from agentic_daytrade_lab.analyst.studies import read_studies
from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.schema import AnalystGroup, AnalystStatistics
from tests import test_books
from tests.test_monitor import Clock, candles, quiet

LAST = date(2026, 12, 20)  # a Sunday: the week is Monday 14 to Sunday 20
NOW = datetime(2026, 12, 21, 4, 30, tzinfo=UTC)  # Monday 01:30 BRT
PAGE_FIXTURE = Path(__file__).parents[1] / "frontend" / "src" / "lib" / "research.fixture.json"
SRC = Path(__file__).parents[1] / "src" / "agentic_daytrade_lab" / "analyst"


def t(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=UTC)


class Journal:
    """Writes journal lines as the bot does: `<root>/journal/BTC/<day>.jsonl`."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, when: datetime, record: dict[str, Any]) -> None:
        folder = self.root / "journal" / "BTC"
        folder.mkdir(parents=True, exist_ok=True)
        line = {"time": when.isoformat(), "asset": "BTC", **record}
        with (folder / f"{when.date().isoformat()}.jsonl").open("a") as out:
            out.write(json.dumps(line) + "\n")

    def live(
        self,
        number: int,
        decided: datetime,
        side: str,
        rule: str,
        regime: str,
        stop: float,
        exits: list[tuple[str, int | None, float, float, datetime]],
    ) -> None:
        """A live trade: the decision, the trade line, one entry fill of 10,000 USD at 50,000,
        and `exits`: (kind, step, amount, price, time); then `trade closed` after the last."""
        self.write(
            decided,
            {
                "decision": f"look to {side}",
                "rule": rule,
                "snapshot": {"close": 50_000.0, "regime": regime},
            },
        )
        self.write(
            decided,
            {
                "event": "mark",
                "kind": "signal",
                "mark_time": decided.isoformat(),
                "price": 50_000.0,
                "side": side,
                "label": f"Look to {side}",
                "trade": number,
                "reason": f"close inside, {regime} gamma",
            },
        )
        self.write(
            decided,
            {
                "event": "trade",
                "trade": number,
                "run": "r",
                "direction": side,
                "decided_at": decided.isoformat(),
                "range": [49_900.0, 50_100.0],
                "last_close": 50_000.0,
                "reason": f"close inside, {regime} gamma",
                "rule": rule,
                "stop": stop,
                "stop_reason": f"stop {stop:,.0f} = swing",
            },
        )
        entry = decided + timedelta(seconds=30)
        self.write(
            entry,
            {
                "event": "fill",
                "trade": number,
                "fill_time": entry.isoformat(),
                "label": f"adl-r-{number}-1",
                "kind": "entry",
                "direction": side,
                "amount": 10_000.0,
                "price": 50_000.0,
                "trade_id": f"T{number}-1",
                "fee": 0.0,
            },
        )
        for i, (kind, step, amount, price, when) in enumerate(exits):
            label = f"adl-r-{number}-1-stop" if kind == "stop" else f"adl-r-{number}-x{step}"
            if step is not None:
                self.write(
                    when - timedelta(seconds=1),
                    {
                        "event": "exit order",
                        "trade": number,
                        "label": label,
                        "step": step,
                        "allocations": [[label, amount]],
                    },
                )
            self.write(
                when,
                {
                    "event": "fill",
                    "trade": number,
                    "fill_time": when.isoformat(),
                    "label": label,
                    "kind": kind,
                    "amount": amount,
                    "price": price,
                    "trade_id": f"T{number}-x{i}",
                    "fee": 0.0,
                },
            )
            mark = "Stop" if kind == "stop" else f"X{step}"
            self.write(
                when,
                {
                    "event": "mark",
                    "kind": "exit",
                    "mark_time": when.isoformat(),
                    "price": price,
                    "side": side,
                    "label": mark,
                    "trade": number,
                    "reason": "a protective stop fired" if kind == "stop" else f"exit step {step}",
                },
            )
        self.write(exits[-1][4], {"event": "trade closed", "trade": number, "reason": "flat"})

    def shadow(
        self, key: str, decided: datetime, side: str, regime: str, exits: list[dict[str, Any]]
    ) -> None:
        self.write(
            decided,
            {
                "event": "shadow signal",
                "shadow": True,
                "trade": key,
                "setup": "defended level",
                "side": side,
                "score": 72,
                "reason": "two rejections and absorption",
                "regime": regime,
            },
        )
        self.write(
            decided,
            {
                "event": "shadow entry",
                "shadow": True,
                "trade": key,
                "side": side,
                "price": 50_000.0,
                "stop": 49_950.0,
            },
        )
        for n, each in enumerate(exits, start=1):
            self.write(
                decided + timedelta(minutes=10 * n),
                {"event": "shadow exit", "shadow": True, "trade": key, **each},
            )


def fixture_week(root: Path) -> None:
    j = Journal(root)
    j.live(
        101,
        t(14, 3),
        "buy",
        "close inside",
        "positive",
        49_500.0,
        [
            ("close", 1, 5_000.0, 50_500.0, t(14, 3, 20)),
            ("stop", None, 5_000.0, 50_000.0, t(14, 3, 40, 10)),
        ],
    )
    j.live(
        102,
        t(16, 15),
        "sell",
        "close inside",
        "negative",
        50_500.0,
        [
            ("stop", None, 10_000.0, 50_500.0, t(16, 15, 25)),
        ],
    )
    j.live(
        103,
        t(17, 10),
        "buy",
        "continuation pullback",
        "positive",
        49_000.0,
        [
            ("close", 4, 7_500.0, 51_000.0, t(17, 11)),
            ("close", 5, 2_500.0, 52_000.0, t(17, 12, 30)),
        ],
    )
    j.shadow(
        "D-1",
        t(19, 2),
        "sell",
        "positive",
        [
            {
                "exit": "stop",
                "price": 50_050.0,
                "r": -1.0,
                "pnl_btc": -0.0002,
                "final": True,
                "mae_r": 1.0,
                "mfe_r": 0.4,
            },
        ],
    )
    j.shadow(
        "D-2",
        t(20, 14),
        "buy",
        "negative",
        [
            {"exit": "partial", "price": 50_050.0, "r": 1.0, "pnl_btc": 0.0002, "final": False},
            {
                "exit": "runner",
                "price": 50_100.0,
                "r": 1.5,
                "pnl_btc": 0.0003,
                "final": True,
                "mae_r": 0.2,
                "mfe_r": 3.1,
            },
        ],
    )
    # the week before: one loss
    j.live(
        90,
        t(8, 15),
        "buy",
        "close inside",
        "positive",
        49_500.0,
        [
            ("stop", None, 10_000.0, 49_500.0, t(8, 15, 30)),
        ],
    )
    # an open trade (no `trade closed`) is not counted
    j.write(
        t(20, 22),
        {
            "event": "trade",
            "trade": 104,
            "run": "r",
            "direction": "buy",
            "decided_at": t(20, 22).isoformat(),
            "range": [1.0, 2.0],
            "last_close": 1.5,
            "rule": "close inside",
            "stop": 1.0,
        },
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    fixture_week(tmp_path)
    BooksStore(tmp_path).write(test_books.book(date(2026, 12, 14), 1_000.0))
    return tmp_path


def week(root: Path, studies: Path | None = None) -> AnalystStatistics:
    return statistics("BTC", "week", LAST, root, BooksStore(root), studies_dir=studies)


def row(groups: list[AnalystGroup], key: str) -> AnalystGroup:
    return next(g for g in groups if g.key == key)


# --- the statistics, against the hand-computed values -------------------------------------------


def test_the_fixture_week_matches_the_hand_computed_statistics(root: Path) -> None:
    stats = week(root)
    assert (stats.first_day, stats.last_day) == ("2026-12-14", "2026-12-20")
    assert (stats.previous_first_day, stats.previous_last_day) == ("2026-12-07", "2026-12-13")
    live = stats.live.all
    assert (live.count, live.wins, live.losses, live.win_rate_pct) == (3, 2, 1, 66.7)
    assert live.expectancy_r == 0.227
    assert live.expectancy_btc == 0.00129138
    assert live.total_btc == 0.00387415
    assert live.total_r == 0.682
    assert (live.avg_win_r, live.avg_loss_r) == (0.841, -1.0)
    assert (live.avg_win_btc, live.avg_loss_btc) == (0.00292718, -0.0019802)
    assert (live.stops_btc, live.stops) == (-0.0019802, 2)
    assert (live.runners_btc, live.runners) == (0.00192308, 1)
    assert (live.mae_r, live.mfe_r, live.excursions) == (None, None, 0)

    by_trade = {x.trade_id: x for x in stats.trades}
    assert by_trade["101"].r == 0.49 and by_trade["101"].pnl_btc == 0.00099010
    assert by_trade["101"].exit == "stop"  # the break-even stop ended it, at 0
    assert by_trade["102"].r == -1.0 and by_trade["102"].pnl_btc == -0.0019802
    assert by_trade["103"].r == 1.192 and by_trade["103"].pnl_btc == 0.00486425
    assert by_trade["103"].exit == "runner"
    assert "104" not in by_trade  # still open
    assert "90" not in by_trade  # the week before

    setups = stats.live.by_setup
    assert [g.key for g in setups] == ["wall range", "continuation"]
    assert row(setups, "wall range").expectancy_r == -0.255
    assert row(setups, "continuation").expectancy_r == 1.192
    sessions = stats.live.by_session
    assert [(g.key, g.count) for g in sessions] == [("Asia", 1), ("Europe", 1), ("US", 1)]
    regimes = stats.live.by_regime
    assert [(g.key, g.count) for g in regimes] == [("positive", 2), ("negative", 1)]
    assert row(regimes, "positive").expectancy_r == 0.841
    assert [(g.key, g.count) for g in stats.live.by_day_type] == [("weekday", 3)]


def test_shadow_trades_are_counted_apart_and_never_in_the_books(root: Path) -> None:
    stats = week(root)
    shadow = stats.shadow.all
    assert (shadow.count, shadow.wins, shadow.losses, shadow.win_rate_pct) == (2, 1, 1, 50.0)
    assert (shadow.expectancy_r, shadow.expectancy_btc) == (0.75, 0.00015)
    assert (shadow.mae_r, shadow.mfe_r, shadow.excursions) == (0.6, 1.75, 2)
    assert (shadow.stops_btc, shadow.stops) == (-0.0002, 1)
    assert (shadow.runners_btc, shadow.runners) == (0.0003, 1)
    assert [(g.key, g.count) for g in stats.shadow.by_setup] == [("defended level", 2)]
    assert [(g.key, g.count) for g in stats.shadow.by_day_type] == [("weekend", 2)]
    assert [(g.key, g.count) for g in stats.shadow.by_session] == [("Asia", 1), ("US", 1)]
    # the books: the live result only
    book = BooksStore(root).read("BTC", date(2026, 12, 14))
    assert book is not None and book.b_btc is not None
    assert stats.books.days == 1
    assert stats.books.live_pnl_btc == 0.00387415
    assert stats.books.live_pnl_b_pct == round(0.00387415 / book.b_btc * 100, 3)
    assert stats.trades[0].pnl_b_pct == round((1 / 1010) / book.b_btc * 100, 3)


def test_the_changes_against_the_previous_week(root: Path) -> None:
    changes = {(c.source, c.metric): c for c in week(root).changes}
    r = changes[("live", "expectancy_r")]
    assert (r.current, r.previous, r.change) == (0.227, -1.0, 1.227)
    count = changes[("live", "count")]
    assert (count.current, count.previous, count.change) == (3, 1, 2)
    win = changes[("live", "win_rate_pct")]
    assert (win.current, win.previous) == (66.7, 0.0)
    shadow = changes[("shadow", "expectancy_r")]
    assert (shadow.current, shadow.previous, shadow.change) == (0.75, None, None)


def test_a_day_report_counts_the_day_by_its_close(root: Path) -> None:
    stats = statistics("BTC", "day", date(2026, 12, 17), root, BooksStore(root))
    assert [x.trade_id for x in stats.trades] == ["103"]
    assert stats.previous_first_day == stats.previous_last_day == "2026-12-16"
    count = next(c for c in stats.changes if c.metric == "count" and c.source == "live")
    assert count.previous == 1


def test_the_live_result_is_the_detail_page_s(root: Path) -> None:
    """The analyst folds the same fill lines as the Detail page: the same P&L in BTC."""
    page = {x.trade_id: x.pnl_btc for x in JournalReader(root, "BTC").trades(t(14, 0).date(), LAST)}
    for trade in read_trades(root, "BTC", date(2026, 12, 14), LAST):
        if trade.source == "live":
            assert round(trade.pnl_btc, 8) == page[trade.trade_id]


def test_the_real_journal_fixture_reads(tmp_path: Path) -> None:
    folder = tmp_path / "journal" / "BTC"
    folder.mkdir(parents=True)
    src = Path(__file__).parent / "fixtures" / "journal" / "BTC" / "2026-12-18.jsonl"
    (folder / src.name).write_text(src.read_text())
    stats = statistics("BTC", "day", date(2026, 12, 18), tmp_path)
    (trade,) = stats.trades
    assert (trade.trade_id, trade.setup, trade.regime, trade.session) == (
        "5992083",
        "wall range",
        "positive",
        "US",
    )
    # both slices stopped at the initial stop: -1 R before fees; the four fills' estimated
    # taker fees (no fee journaled before #215) take it further
    assert trade.exit == "stop" and trade.r is not None and trade.r < -1.0
    fees = sum(0.0005 * a / p for a, p in [(7_910, 45_626.5), (6_760, 45_560.0)])
    fees += 0.0005 * 14_670 / 45_462.0
    assert trade.fees_btc == pytest.approx(fees, abs=1e-8)
    page = JournalReader(tmp_path, "BTC").day(date(2026, 12, 18), t(20, 0)).trades[0]
    assert trade.pnl_btc == page.pnl_btc  # the same net as the Detail page
    assert stats.live.all.fees_btc == stats.books.live_fees_btc == trade.fees_btc
    assert any("20:40:10 UTC Stop at 45462.0" in line for line in trade.lines)


# --- the studies' JSON summaries ----------------------------------------------------------------


def write_study(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "defended-levels.json").write_text(
        json.dumps(
            {
                "study": "defended-levels",
                "title": "Defended levels",
                "status": "too few cases",
                "updated": "2026-12-21",
                "summary": "Too few cases to conclude.",
                "findings": [
                    {
                        "name": "hold rate",
                        "value": 0.62,
                        "unit": "rate",
                        "n": 41,
                        "low": 0.47,
                        "high": 0.75,
                    }
                ],
            }
        )
    )
    (folder / "broken.json").write_text("{not json")
    (folder / "defended-levels.md").write_text("# For people\n")


def test_the_studies_summaries_are_read_and_a_broken_one_is_named(tmp_path: Path) -> None:
    write_study(tmp_path / "research")
    studies, missing = read_studies(tmp_path / "research")
    (study,) = studies
    assert (study.study, study.status, study.doc) == (
        "defended-levels",
        "too few cases",
        "docs/research/defended-levels.md",
    )
    assert study.findings[0].value == 0.62 and study.findings[0].n == 41
    assert missing == ["study broken.json skipped: JSONDecodeError"]
    assert read_studies(tmp_path / "none")[0] == []


# --- the narrative and its number check ---------------------------------------------------------

GOOD = {
    "worked": [
        "The continuation trade 103 earned 1.192 R (trade 103, 12:30 UTC), the runner "
        "0.00192308 BTC on the 5 min chart."
    ],
    "failed": [
        "Trade 102 hit its stop for -1 R (trade 102, 15:25 UTC) in negative gamma; the stops "
        "cost 0.00198 BTC over 2 fills."
    ],
    "proposals": [
        {
            "parameter": "wall range in negative gamma",
            "change": "run a shadow challenger that skips it",
            "evidence": "wall range expectancy -0.255 R over 2 trades; win rate 66.7 % overall",
        }
    ],
}


def reply(content: dict[str, Any] | str) -> str:
    return content if isinstance(content, str) else json.dumps(content)


def test_a_narrative_whose_numbers_are_all_in_the_statistics_passes(root: Path) -> None:
    stats = week(root)
    model = FakeListChatModel(responses=[reply(GOOD)])
    narrative = write_narrative(stats, model, "fake")
    assert narrative.check == "passed", narrative.reason
    assert narrative.proposals[0].parameter == "wall range in negative gamma"
    text = markdown(build_report(stats, narrative, NOW))
    assert "## What worked" in text and "1.192 R" in text
    assert "proposal — needs the owner's approval" in text


def test_a_fabricated_number_fails_the_check_and_the_report_is_statistics_only(
    root: Path,
) -> None:
    stats = week(root)
    bad = json.loads(json.dumps(GOOD))
    bad["worked"].append("The win rate in Asia was 83 %.")  # 83 is nowhere in the statistics
    model = FakeListChatModel(responses=[reply(bad), reply(bad)])
    narrative = write_narrative(stats, model, "fake")
    assert narrative.check == "failed"
    assert narrative.unmatched == ["83"]
    assert narrative.worked == [] and narrative.proposals == []
    assert narrative.rejected is not None and "83 %" in narrative.rejected
    text = markdown(build_report(stats, narrative, NOW))
    assert "FAILED, statistics only" in text and "## What worked" not in text
    assert "## Live trades" in text


def test_one_retry_names_the_numbers_and_a_corrected_reply_passes(root: Path) -> None:
    stats = week(root)
    bad = json.loads(json.dumps(GOOD))
    bad["failed"] = ["Trade 102 lost 0.0031 BTC."]
    model = FakeListChatModel(responses=[reply(bad), reply(GOOD)])
    assert write_narrative(stats, model, "fake").check == "passed"


@pytest.mark.parametrize(
    ("text", "unmatched"),
    [
        ("Live expectancy 0.227 R, 0.23 R rounded, 66.67 % wins.", []),
        ("Trade 101 made 0.00099 BTC; X1 then a stop, E1 on the 30 s chart, C3 and §8.", []),
        ("Trade 101 (2026-12-14 03:20 UTC) and 03:40:10.", []),
        ("Trade 101 at 04:15 UTC.", ["04:15"]),
        ("A study holds 62 % of its levels, n = 41.", []),
        ("Expectancy 0.9 R, 0.35 R.", ["0.9", "0.35"]),
        ("Lost 1,250 BTC.", ["1,250"]),
    ],
)
def test_the_number_check(root: Path, text: str, unmatched: list[str]) -> None:
    write_study(root / "research")
    assert check_numbers([text], week(root, root / "research")) == unmatched


def test_no_model_gives_the_statistics_only_report(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a model that errors (Ollama not running)
    class Down(FakeListChatModel):
        def invoke(self, *args: Any, **kwargs: Any) -> Any:
            raise ConnectionError("connection refused")

    narrative = write_narrative(week(root), Down(responses=[""]), "ollama")
    assert (narrative.check, narrative.reason) == (
        "no_llm",
        "the model did not answer (ConnectionError)",
    )
    # no provider configured at all
    for name in ("GOOGLE_API_KEY", "ADL_GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None, light_providers=["gemini"])  # type: ignore[call-arg]
    narrate = analyst_cli.llm_narrator(settings)
    assert narrate(week(root)).check == "no_llm"
    # and `--no-llm`
    reports = root / "out"
    assert (
        analyst_cli.main(
            [
                "--root",
                str(root),
                "--reports-root",
                str(reports),
                "--studies",
                str(root / "none"),
                "--no-llm",
                "run",
                "--period",
                "week",
                "--date",
                "2026-12-20",
            ]
        )
        == 0
    )
    saved = json.loads((reports / "reports" / "analyst" / "2026-12-20-week.json").read_text())
    assert saved["narrative"]["check"] == "no_llm"
    assert saved["statistics"]["live"]["all"]["expectancy_r"] == 0.227
    md = (reports / "reports" / "analyst" / "2026-12-20-week.md").read_text()
    assert "no narrative, statistics only" in md and "| All | all | 3 | 66.7 | 0.227 |" in md


# --- the schedule -----------------------------------------------------------------------------


def test_the_schedule_runs_only_at_night_and_the_week_on_saturday(tmp_path: Path) -> None:
    store = ReportStore(tmp_path)
    brt = timedelta(hours=3)  # 01:00 BRT is 04:00 UTC
    tuesday_day = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
    assert analyst_cli.due(tuesday_day, store) == []
    tuesday_night = datetime(2026, 12, 22, 1, 30, tzinfo=UTC) + brt
    assert analyst_cli.due(tuesday_night, store) == [("day", date(2026, 12, 21))]
    saturday_night = datetime(2026, 12, 26, 2, 0, tzinfo=UTC) + brt
    assert analyst_cli.due(saturday_night, store) == [
        ("day", date(2026, 12, 25)),
        ("week", date(2026, 12, 25)),
    ]
    assert analyst_cli.due(datetime(2026, 12, 26, 6, 0, tzinfo=UTC) + brt, store) == []
    # written already: not again
    folder = store.directory()
    folder.mkdir(parents=True)
    (folder / "2026-12-25.json").write_text("{}")
    (folder / "2026-12-25-week.json").write_text("{}")
    assert analyst_cli.due(saturday_night, store) == []


# --- read only: the analyst never changes the bot ---------------------------------------------


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    }


def test_the_analyst_never_changes_the_bot(root: Path) -> None:
    """It writes only its reports: the journal and the books are byte for byte as they were,
    and it imports nothing that can place an order or steer the bot."""
    before = snapshot(root)
    model = FakeListChatModel(responses=[reply(GOOD)])
    roots = analyst_cli.Roots(root, root, root, root / "none")
    analyst_cli.run_report(
        "week", LAST, roots, "BTC", NOW, lambda s: write_narrative(s, model, "fake")
    )
    after = snapshot(root)
    assert {k: v for k, v in after.items() if k in before} == before
    assert sorted(set(after) - set(before)) == [
        "reports/analyst/2026-12-20-week.json",
        "reports/analyst/2026-12-20-week.md",
    ]
    forbidden = (
        "bot.trader",
        "bot.control",
        "bot.cli",
        "execution",
        "trading.entries",
        "trading.exits",
        "range_widths",
        "range_settings",
    )
    for path in SRC.glob("*.py"):
        imports = [
            line for line in path.read_text().splitlines() if line.startswith(("import ", "from "))
        ]
        assert not [i for i in imports if any(f in i for f in forbidden)], path.name


# --- the API and the page's fixture -----------------------------------------------------------


def write_reports(root: Path) -> ReportStore:
    store = ReportStore(root / "reports-root")
    model = FakeListChatModel(responses=[reply(GOOD)])
    write_study(root / "research")
    stats = week(root, root / "research")
    store.write(build_report(stats, write_narrative(stats, model, "ollama qwen"), NOW))
    day = statistics("BTC", "day", date(2026, 12, 17), root, BooksStore(root))
    bad = {"worked": ["Trade 103 made 9.99 BTC."], "failed": [], "proposals": []}
    model = FakeListChatModel(responses=[reply(bad), reply(bad)])
    store.write(build_report(day, write_narrative(day, model, "ollama qwen"), NOW))
    return store


def client_for(reports: ReportStore | None) -> TestClient:
    market = Market("BTC", candles(20, end=NOW), started=NOW)
    service = MarketService(market, quiet, clock=Clock(NOW))
    return TestClient(create_app(service, reports=reports))


def test_the_api_lists_and_opens_the_reports(root: Path) -> None:
    store = write_reports(root)
    with client_for(store) as client:
        listed = client.get("/api/analyst/reports").json()
        assert listed["found"] is True
        assert [(r["id"], r["check"]) for r in listed["reports"]] == [
            ("2026-12-20-week", "passed"),
            ("2026-12-17", "failed"),
        ]
        assert listed["reports"][0]["live_expectancy_r"] == 0.227
        assert listed["reports"][0]["proposals"] == 1
        report = client.get("/api/analyst/reports/2026-12-20-week").json()
        assert report["statistics"]["shadow"]["all"]["expectancy_r"] == 0.75
        assert report["narrative"]["proposals"][0]["parameter"] == "wall range in negative gamma"
        assert client.get("/api/analyst/reports/2026-12-01").status_code == 404
        assert client.get("/api/analyst/reports/..%2F..%2Fetc").status_code == 404
    with client_for(None) as client:
        assert client.get("/api/analyst/reports").json() == {
            "reports": [],
            "found": False,
            "unreadable": [],
        }


def test_an_unreadable_report_is_named_not_fatal(root: Path) -> None:
    store = write_reports(root)
    (store.directory() / "2026-12-18.json").write_text("{broken")
    listed = store.list()
    assert listed.unreadable == ["2026-12-18.json"]
    assert len(listed.reports) == 2


def test_the_page_s_fixture_is_what_the_server_sends(root: Path) -> None:
    """`frontend/src/lib/research.fixture.json` (the page's Vitest and Playwright tests) is this
    world as the server answers it. `ADL_WRITE_FIXTURES=1` writes it again."""
    store = write_reports(root)
    with client_for(store) as client:
        answers = {
            "list": client.get("/api/analyst/reports").json(),
            "week": client.get("/api/analyst/reports/2026-12-20-week").json(),
            "day": client.get("/api/analyst/reports/2026-12-17").json(),
        }
    if os.environ.get("ADL_WRITE_FIXTURES"):
        PAGE_FIXTURE.write_text(json.dumps(answers, ensure_ascii=False) + "\n")
    assert json.loads(PAGE_FIXTURE.read_text()) == answers
