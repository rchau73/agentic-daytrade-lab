"""A power-cut-safe journal (#393, part 3; decision 2026-12-28 "the exchange is the truth").

- Every line the bot writes goes out whole, in one `write`, then `fsync`.
- Reading skips a torn line, never crashes, and reports it once; the start line names it.
- The next line after a torn one starts on its own line.
- The rules' per-trade state a restart used to reset is rebuilt from the journal: the pullback
  setup's end, the re-entries' VWAP cross used and their time stops done.

No network: `FakeDeribit` and `tests/test_bot.py`'s `World`.
"""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.bot import journal as bj
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.trading import pullback, reentry
from tests.test_bot import (  # noqa: F401  (the autouse fixtures: no real key, the old rules)
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    no_real_trading_key,
    open_trade,
    run,
)

AT = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def test_the_event_names_are_the_rules() -> None:
    assert bj.PULLBACK == pullback.LIVE_EVENT
    assert bj.REENTRY == reentry.EVENT


def test_each_line_is_written_whole_and_synced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[int] = []
    real = bj.os.fsync
    monkeypatch.setattr(bj.os, "fsync", lambda fd: (synced.append(fd), real(fd)))
    journal = BotJournal(tmp_path, "BTC")
    journal.write(AT, "bot", status="started")
    journal.write_line(AT, '{"time": "2026-12-18T12:00:00+00:00", "event": "slice"}')
    assert len(synced) == 2
    assert [x["event"] for x in journal.lines(AT.date())] == ["bot", "slice"]
    assert journal.path(AT).read_bytes().endswith(b"\n")


def test_a_torn_last_line_is_skipped_reported_once_and_closed_before_the_next(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Gherkin: given a power cut tore the journal's last line, when the bot reads it, then the
    line is skipped and reported once, never a crash; the next line it writes is whole."""
    first = BotJournal(tmp_path, "BTC")
    first.write(AT, "bot", status="started")
    with first.path(AT).open("ab") as raw:
        raw.write(b'{"time": "2026-12-18T12:00:01+00:00", "event": "fi')  # the power cut
    caplog.set_level(logging.WARNING)
    again = BotJournal(tmp_path, "BTC")
    assert [x["event"] for x in again.lines(AT.date())] == ["bot"]
    assert [x["event"] for x in again.lines(AT.date())] == ["bot"]
    assert again.torn == [f"{AT.date().isoformat()}.jsonl:2"]
    assert caplog.text.count("is not whole") == 1
    again.write(AT + timedelta(seconds=2), "bot", status="stopped")
    assert "ends in a torn line" in caplog.text
    assert [x.get("status") for x in again.lines(AT.date())] == ["started", "stopped"]
    assert again.torn == [f"{AT.date().isoformat()}.jsonl:2"]


def test_a_restart_after_a_torn_line_resumes_and_names_it(tmp_path: Path) -> None:
    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        assert world.client is not None
        await world.client.close()
        with bot.journal.path(world.candles[-1].end).open("ab") as raw:
            raw.write(b'{"event": "exit ord')  # killed mid-line
        after = await world.start(world.candles[-1].end + timedelta(seconds=20), run=RUN)
        assert after.trade is not None and after.trade.trade == bot.trade.trade  # type: ignore[union-attr]
        lines = list(after.journal.lines(world.candles[-1].end.date()))  # skips the torn one
        [start] = [x for x in lines if x.get("event") == "bot" and x.get("status") == "resumed"]
        assert len(start["reconciled"]["torn_lines"]) == 1
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_a_restart_keeps_the_pullback_end_and_the_re_entries_state(tmp_path: Path) -> None:
    """Before #393 a restart reset them: a pullback setup that had ended could fire again, a
    VWAP cross already re-entered could be re-entered, a time stop that ran could run again."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)
        trade = bot.trade
        assert trade is not None and world.client is not None
        at = world.candles[-1].end
        label = f"adl-{RUN}-{trade.trade}-9"
        cross = at - timedelta(minutes=10)
        bot.journal.write(at, pullback.LIVE_EVENT, trade=trade.trade, status="signal", reason="s")
        bot.journal.write(at, pullback.LIVE_EVENT, trade=trade.trade, status="ended",
                          reason="the trend ends: a close below SMA 20")  # fmt: skip
        bot.journal.write(at, reentry.EVENT, trade=trade.trade, status="signal", reason="r",
                          cross=cross)  # fmt: skip
        bot.journal.write(at, reentry.EVENT, trade=trade.trade, status="time stop",
                          reason="t", label=label)  # fmt: skip
        await world.client.close()
        after = await world.start(at + timedelta(seconds=20), run=RUN)
        again = after.trade
        assert again is not None
        assert again.pb_state == pullback.State(
            trend_seen=True, ended="the trend ends: a close below SMA 20", signals=1
        )
        assert again.re_state == reentry.State(vwap_used=cross, signals=1)
        assert again.re_timers == {label: None}
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)
