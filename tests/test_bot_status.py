"""`adl-bot status` and `adl-guard` read the open trade the same way (#135).

On 2026-12-18 at 16:37 UTC the bot had trade 5992036 open (sold 7,910 USD at 45,715.5, a
reduce-only stop at 45,786). The guard, run with `--journal-root /app/bot`, said busy; `docker
exec adl-btc-bot-1 adl-bot status`, run with no arguments, read `data/journal/BTC` (the data
volume, where no journal is) and said "open trade: none". The journal lines below have the
shapes the bot writes (`bot/trader.py`: `trade`, `fill`, `mark`, `open trade`; the entries'
`slice` and `filled` from `trading/entries.journal_line`).
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab import guard
from agentic_daytrade_lab.bot import cli
from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import read_open_trade
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow

TRADE = 5992036
RUN = "1218091500"
DECIDED = datetime(2026, 12, 18, 16, 20, tzinfo=UTC)  # trade_number(DECIDED) == TRADE
NOW = datetime(2026, 12, 18, 16, 37, 10, tzinfo=UTC)
LABEL = f"adl-{RUN}-{TRADE}-1"


def at(minutes: float) -> str:
    return (DECIDED + timedelta(minutes=minutes)).isoformat()


def open_trade_lines(day_card: bool = True) -> list[dict[str, Any]]:
    """Trade 5992036 as the bot journaled it: decided, one slice placed and filled, its stop."""
    base = {"asset": "BTC", "trade": TRADE}
    lines: list[dict[str, Any]] = [
        {"time": at(0), "asset": "BTC", "event": "mark", "kind": "signal", "mark_time": at(0),
         "price": 45_690.0, "side": "sell", "label": "Look to sell", "trade": TRADE,
         "reason": "rejection at the call range"},
        {"time": at(0), **base, "event": "trade", "run": RUN, "direction": "sell",
         "decided_at": at(0), "range": [45_600.0, 45_782.5], "last_close": 45_690.0,
         "reason": "rejection at the call range", "rule": "rejection"},
        {"time": at(1), "trade": TRADE, "direction": "sell", "reason": "go: sell stop-limit",
         "slice": 1, "event": "slice", "amount": 7_910.0, "margin": 40.0, "trigger": 45_716.0,
         "limit": 45_715.0, "stop": 45_786.0},
        {"time": at(2), **base, "event": "fill", "fill_time": at(2), "label": LABEL,
         "kind": "entry", "direction": "sell", "amount": 7_910.0, "price": 45_715.5,
         "trade_id": "TN-1"},
        {"time": at(2.5), "trade": TRADE, "direction": "sell", "reason": "slice 1 of 5 filled",
         "slice": 1, "event": "filled", "filled": 7_910.0, "stop": 45_786.0, "slices": 1,
         "protected": 7_910.0},
        {"time": at(2.5), "asset": "BTC", "event": "mark", "kind": "stop", "mark_time": at(2.5),
         "price": 45_786.0, "side": "sell", "label": "Stop", "trade": TRADE,
         "stops": [{"price": 45_786.0, "amount": 7_910.0}]},
        {"time": at(10), "trade": TRADE, "direction": "sell", "reason": "5-minute decision",
         "slice": None, "event": "build ended", "slices": 1, "filled": 7_910.0,
         "stop": 45_786.0},
    ]  # fmt: skip
    if day_card:
        lines.append(
            {"time": at(10), **base, "event": "open trade", "run": RUN, "status": "open",
             "side": "sell", "decided_at": at(0), "range": [45_600.0, 45_782.5],
             "average_entry": 45_715.5, "slices": 1, "max_slices": 5, "filled": 7_910.0,
             "open": 7_910.0, "stops": [{"price": 45_786.0, "amount": 7_910.0}], "exits": [],
             "steps_taken": 0, "build": "5-minute decision"}
        )  # fmt: skip
    return lines


def write_journal(root: Path, lines: list[dict[str, Any]], day: str = "2026-12-18") -> None:
    path = root / "journal" / "BTC" / f"{day}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in lines))


def write_market(root: Path) -> None:
    """A fresh price between the walls, so the guard's only concern is the trade."""
    minute = NOW.replace(second=0)
    candle = Candle(minute - timedelta(seconds=30), timedelta(seconds=30), *[44_000.0] * 4,
                    1.0, 1.0, 2)  # fmt: skip
    CandleStore(root).write("BTC-PERPETUAL", [candle])
    WallStore(root).append(
        WallRow(
            time=minute,
            asset="BTC",
            spot=44_000.0,
            expiry=None,
            call_wall=46_500.0,
            put_wall=42_000.0,
            call_low=46_400.0,
            call_high=46_600.0,
            put_low=41_900.0,
            put_high=42_100.0,
            flip=None,
            regime=None,
            score=None,
            reason=None,
            half_width_pct=0.2,
        )
    )


def status(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = cli.status(root, "BTC", Control(root, "BTC"), NOW)
    return code, capsys.readouterr().out


def test_status_shows_the_open_trade(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Given the journal of 2026-12-18 with trade 5992036 open (1 slice, 7,910 USD at 45,715.5,
    stop 45,786), then adl-bot status prints that trade with its stop."""
    write_journal(tmp_path, open_trade_lines())
    code, out = status(tmp_path, capsys)
    assert code == 0
    assert "bot BTC: trading" in out
    assert f"trade {TRADE} open (sell, position open)" in out
    assert "slices 1 of 5, filled 7,910 USD, average entry 45,715.5, open 7,910 USD" in out
    assert "stops 45,786.0 x 7,910" in out
    assert "exits taken: none" in out
    assert "none" not in out.splitlines()[2]


def test_status_without_the_card_reads_the_lines_that_built_the_trade(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_journal(tmp_path, open_trade_lines(day_card=False))
    _, out = status(tmp_path, capsys)
    assert f"trade {TRADE} open (sell, position open)" in out
    assert "slices 1, filled 7,910 USD" in out and "stops 45,786.0 x 7,910" in out


def test_a_trade_opened_yesterday_is_still_shown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An open trade carries over 00:00 (C8): status walks the days before today too."""
    write_journal(tmp_path, open_trade_lines(), day="2026-12-17")
    assert f"trade {TRADE} open" in status(tmp_path, capsys)[1]


def test_status_and_the_guard_agree(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Given any journal, adl-bot status and adl-guard report the same open trade, or both none."""
    data, bot = tmp_path / "data", tmp_path / "bot"
    write_market(data)
    closed = {"time": at(30), "asset": "BTC", "event": "trade closed", "trade": TRADE}
    for lines in ([], open_trade_lines(), open_trade_lines(day_card=False),
                  [*open_trade_lines(), closed]):  # fmt: skip
        write_journal(bot, lines)
        argv = ["--root", str(data), "--journal-root", str(bot), "--asset", "BTC"]
        code = guard.main(argv, now=NOW)
        said = capsys.readouterr().out
        headline = read_open_trade(bot, "BTC", NOW).headline()
        shown = status(bot, capsys)[1]
        assert headline in said and headline in shown
        assert code == 0  # #393: a trade open no longer holds a deploy; it is named


def test_a_missing_journal_is_said_not_read_as_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The bug: status looked in the data volume, found no journal and printed "none"."""
    write_journal(tmp_path / "bot", open_trade_lines())
    code, out = status(tmp_path / "data", capsys)
    assert code == 1
    assert "missing: wrong --journal-root?" in out
    assert f"no journal at {tmp_path / 'data' / 'journal' / 'BTC'}" in out


def test_the_stack_s_environment_points_status_at_the_bot_s_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`docker exec <bot> adl-bot status`, no arguments: ADL_JOURNAL_ROOT (compose: /app/bot)."""
    monkeypatch.chdir(tmp_path)  # no .env, and `data` here is the empty data volume
    monkeypatch.setenv("ADL_ASSET", "BTC")
    monkeypatch.setenv("ADL_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("ADL_JOURNAL_ROOT", str(tmp_path / "bot"))
    today = datetime.now(UTC).date().isoformat()
    write_journal(tmp_path / "bot", open_trade_lines(), day=today)
    Control(tmp_path / "bot", "BTC").stop("pause")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "bot BTC: pause" in out and f"trade {TRADE} open (sell, position open)" in out
