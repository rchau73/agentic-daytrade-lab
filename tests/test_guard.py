"""`adl-guard` (#124): busy at a wall range, with an order in flight (#393), on stale data;
otherwise quiet. Since #393 a trade open is named, not busy.

Synthetic stores (candles, a wall row) and a fake bot journal, written with the same classes the
recorders and the bot use, so the guard reads exactly what they write.
"""

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab import guard
from agentic_daytrade_lab.bot.control import Control, Mode
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow

NOW = datetime(2026, 12, 18, 5, 0, 10, tzinfo=UTC)  # 02:00 BRT
THIRTY_S = timedelta(seconds=30)
# Call wall 45,500 and put wall 43,000, half-width 0.5 %: the call range is 45,272.5-45,727.5.
CALL = (45_272.5, 45_727.5)
PUT = (42_785.0, 43_215.0)


MINUTE = NOW.replace(second=0)


def write_price(root: Path, price: float, closed: datetime = MINUTE) -> None:
    start = closed - THIRTY_S
    candle = Candle(start, THIRTY_S, price, price, price, price, 1.0, 1.0, 2)
    CandleStore(root).write("BTC-PERPETUAL", [candle])


def write_walls(root: Path, time: datetime = MINUTE, reason: str | None = None) -> None:
    WallStore(root).append(
        WallRow(
            time=time,
            asset="BTC",
            spot=44_000.0,
            expiry=None,
            call_wall=None if reason else 45_500.0,
            put_wall=None if reason else 43_000.0,
            call_low=None if reason else CALL[0],
            call_high=None if reason else CALL[1],
            put_low=None if reason else PUT[0],
            put_high=None if reason else PUT[1],
            flip=None,
            regime=None,
            score=None,
            reason=reason,
            half_width_pct=0.5,
        )
    )


def write_journal(root: Path, *records: dict[str, object]) -> None:
    path = root / "journal" / "BTC" / f"{NOW.date().isoformat()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def trade_line(number: int = 1) -> dict[str, object]:
    return {
        "time": (NOW - timedelta(minutes=20)).isoformat(),
        "asset": "BTC",
        "event": "trade",
        "trade": number,
        "run": "r1",
        "direction": "short",
        "decided_at": (NOW - timedelta(minutes=20)).isoformat(),
        "range": list(CALL),
        "previous_close": 45_400.0,
    }


def market(tmp_path: Path, price: float) -> Path:
    write_price(tmp_path, price)
    write_walls(tmp_path)
    return tmp_path


def run(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = guard.main(["--root", str(root), "--asset", "BTC"], now=NOW)
    return code, capsys.readouterr().out


def test_no_deploy_at_the_wall(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Given the last price 45,300 and the call range 45,272.5-45,727.5, then the guard says
    "busy: price inside the call range" and exits 1 (deploy.sh refuses: tests/test_deploy.py)."""
    code, out = run(market(tmp_path, 45_300.0), capsys)
    assert code == 1
    assert "busy: price 45,300.0 inside the call range 45,272.5-45,727.5" in out


def test_the_benchmark_pauses_at_a_wall(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Given 02:00 BRT and the price within one range width of the put range (its low 42,785
    minus the half-width 215 is 42,570), then the guard is busy: the night job pauses on it
    (tests/test_bench_night.py)."""
    code, out = run(market(tmp_path, 42_600.0), capsys)
    assert code == 1
    assert "busy: price 42,600.0 within one range width of the put range" in out
    # just past the band: quiet
    code, out = run(market(tmp_path, 42_560.0), capsys)
    assert code == 0 and out.startswith("quiet:")


def test_the_band_reaches_one_half_width_beyond_each_side_of_the_call_range() -> None:
    row = WallRow(NOW, "BTC", 0.0, None, 45_500.0, None, *CALL, None, None, None, None, None)
    assert guard.wall_reasons(45_955.0, row)[0]  # 45,727.5 + 227.5
    assert guard.wall_reasons(45_045.0, row)[0]  # 45,272.5 - 227.5
    busy, quiet = guard.wall_reasons(45_956.0, row)
    assert busy == [] and "no put wall" in quiet


def test_quiet_between_the_walls_with_no_trade(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run(market(tmp_path, 44_000.0), capsys)
    assert code == 0
    assert out.startswith("quiet:") and "no open trade" in out


def test_a_trade_open_no_longer_holds_a_deploy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#393 (decision 2026-12-28, "the exchange is the truth": deploys may restart with a trade
    open once the crash tests pass; they wait only for an order in flight and for a wall).
    Given the bot has an open trade in its journal (entries still working), then quiet, and the
    trade is named."""
    root = market(tmp_path, 44_000.0)
    write_journal(root, trade_line())
    code, out = run(root, capsys)
    assert code == 0
    assert "the bot has trade 1 open (short, entries working): a restart resumes it" in out


def test_an_order_in_flight_holds_a_deploy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = market(tmp_path, 44_000.0)
    health.write_orders_in_flight(root, "BTC", 1, NOW - timedelta(seconds=2))
    code, out = run(root, capsys)
    assert code == 1 and "busy: the bot has 1 order request(s) in flight (since 2 s)" in out
    health.write_orders_in_flight(root, "BTC", 0, NOW)
    assert run(root, capsys)[0] == 0


def test_a_stale_in_flight_flag_does_not_hold_a_deploy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A bot that stopped mid-request left the flag up: a restart is what it needs."""
    root = market(tmp_path, 44_000.0)
    health.write_orders_in_flight(root, "BTC", 2, NOW - timedelta(minutes=5))
    code, out = run(root, capsys)
    assert code == 0 and "an in-flight flag 300 s old" in out


def test_an_unreadable_in_flight_flag_cannot_tell(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = market(tmp_path, 44_000.0)
    path = health.orders_path(root, "BTC")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{torn")
    code, out = run(root, capsys)
    assert code == 1 and "cannot be read" in out


def test_busy_at_a_wall_still_names_the_trade(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = market(tmp_path, 45_300.0)
    write_journal(root, trade_line())
    code, out = run(root, capsys)
    assert code == 1 and "busy: price 45,300.0 inside the call range" in out
    assert "also: " in out and "the bot has trade 1 open" in out


def test_a_closed_trade_is_quiet(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = market(tmp_path, 44_000.0)
    closed = {"time": NOW.isoformat(), "asset": "BTC", "event": "trade closed", "trade": 1}
    write_journal(root, trade_line(), closed)
    assert run(root, capsys)[0] == 0


def test_the_journal_is_read_from_its_own_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """In the stack the journal is the bot's volume (/app/bot), not the data volume."""
    data = market(tmp_path / "data", 44_000.0)
    write_journal(tmp_path / "bot", trade_line(7))
    argv = ["--root", str(data), "--journal-root", str(tmp_path / "bot"), "--asset", "BTC"]
    assert guard.main(argv, now=NOW) == 0  # #393: a trade open no longer holds a deploy
    assert "trade 7 open" in capsys.readouterr().out
    health.write_orders_in_flight(tmp_path / "bot", "BTC", 1, NOW)  # the bot's volume too
    assert guard.main(argv, now=NOW) == 1


def test_stale_candles_are_busy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_price(tmp_path, 44_000.0, closed=NOW.replace(second=0) - timedelta(minutes=5))
    write_walls(tmp_path)
    code, out = run(tmp_path, capsys)
    assert code == 1 and "busy: data stale: the last BTC-PERPETUAL candle is" in out


def test_no_data_at_all_is_busy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(tmp_path, capsys)
    assert code == 1
    assert "no BTC-PERPETUAL candles" in out and "no BTC wall row" in out


def test_stale_walls_are_busy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_price(tmp_path, 44_000.0)
    write_walls(tmp_path, time=NOW.replace(second=0) - timedelta(minutes=10))
    code, out = run(tmp_path, capsys)
    assert code == 1 and "the last BTC wall row is 610 s old" in out


def test_a_row_without_walls_is_busy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_price(tmp_path, 44_000.0)
    write_walls(tmp_path, reason="no 0DTE chain")
    code, out = run(tmp_path, capsys)
    assert code == 1 and "no walls: no 0DTE chain" in out


# The walls while the bot is paused and flat (the owner, 2026-12-27: "being on the range does not
# add any risk as no trade will be raised"; 2026-12-30, translated: "you don't even need to worry
# whether the price is at a range, as we have no trade open").


def pause(root: Path, mode: Mode = "pause") -> None:
    Control(root, "BTC").stop(mode, by="monitor", at=NOW)


def test_paused_and_flat_ignores_the_wall(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Given the bot paused (control/BTC/stop holds `pause`), no trade open, nothing in flight
    and the price inside the call range, then quiet: the wall is named and ignored."""
    root = market(tmp_path, 45_300.0)
    pause(root)
    code, out = run(root, capsys)
    assert code == 0 and out.startswith("quiet:")
    assert (
        "price 45,300.0 inside the call range 45,272.5-45,727.5 (Call 1): ignored, "
        "the bot is paused and flat"
    ) in out


def test_stopped_and_flat_ignores_the_wall(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = market(tmp_path, 42_600.0)
    pause(root, "flatten")
    code, out = run(root, capsys)
    assert code == 0 and "ignored, the bot is stopped and flat" in out


def test_paused_with_a_trade_open_counts_the_wall(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = market(tmp_path, 45_300.0)
    pause(root)
    write_journal(root, trade_line())
    code, out = run(root, capsys)
    assert code == 1 and "busy: price 45,300.0 inside the call range" in out
    assert "ignored" not in out


def test_paused_with_a_manual_trade_open_counts_the_wall(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Auto off is when the owner trades by hand (#269): their open trade counts the walls."""
    root = market(tmp_path, 45_300.0)
    pause(root)
    opened = {"time": NOW.isoformat(), "asset": "BTC", "event": "manual", "action": "opened"}
    write_journal(root, {**opened, "trade": 3})
    code, out = run(root, capsys)
    assert code == 1 and "busy: price 45,300.0 inside the call range" in out
    assert "the owner has manual trade 3 open" in out


def test_not_paused_counts_the_wall(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = market(tmp_path, 45_300.0)
    Control(root, "BTC").start()
    code, out = run(root, capsys)
    assert code == 1 and "busy: price 45,300.0 inside the call range" in out


def test_paused_on_stale_data_is_busy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_price(tmp_path, 45_300.0, closed=MINUTE - timedelta(minutes=5))
    write_walls(tmp_path)
    pause(tmp_path)
    code, out = run(tmp_path, capsys)
    assert code == 1 and "busy: data stale: the last BTC-PERPETUAL candle is" in out


def test_paused_with_an_order_in_flight_is_busy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = market(tmp_path, 45_300.0)
    pause(root)
    health.write_orders_in_flight(root, "BTC", 1, NOW - timedelta(seconds=2))
    code, out = run(root, capsys)
    assert code == 1
    assert "busy: price 45,300.0 inside the call range" in out
    assert "busy: the bot has 1 order request(s) in flight" in out


def test_an_unreadable_stop_file_counts_as_not_paused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    """A stop file that cannot be read (here a directory in its place) is not a pause to the
    guard: the wall counts, and the error is named and logged, not swallowed."""
    root = market(tmp_path, 45_300.0)
    Control(root, "BTC").path.mkdir(parents=True)
    with caplog.at_level(logging.WARNING, logger="agentic_daytrade_lab.guard"):
        code, out = run(root, capsys)
    assert code == 1 and "busy: price 45,300.0 inside the call range" in out
    assert "the bot's stop file cannot be read" in out and "counted as not paused" in out
    assert "cannot be read" in caplog.text


def test_the_bot_still_reads_an_unreadable_stop_file_as_a_pause(tmp_path: Path) -> None:
    """Only the guard reads it as not paused: the bot itself stays safe (`Control.read`)."""
    control = Control(tmp_path, "BTC")
    control.path.mkdir(parents=True)
    assert control.read() == "pause"
    with pytest.raises(OSError):
        control.read_stop_or_raise()
