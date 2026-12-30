"""The Wyckoff labeller out of `research/` (PRD v3.48, decision 2026-12-30): one causal definition
for the study and the bot.

The decision: "The labeller moves out of `research/`. The bot never imports research code
(AGENTS.md rule 6), so the labeller moves to a module the bot and the study both use, under one
definition." So: `data/wyckoff.py` is pure; the study's `direction_filters.wyckoff` feeds it; the
bot's `shadow/direction_live.py` feeds it from the stores close by close. These tests check that
the bot's path gives the study's phases close for close (on the study's own test day), that a
phase reads closed candles only, and that the work per close does not grow with history.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data import wyckoff as wy
from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.store import CandleStore
from agentic_daytrade_lab.research import direction_filters as df
from agentic_daytrade_lab.shadow.direction_live import DirectionShadows
from agentic_daytrade_lab.trading import playbook
from tests.fake_deribit import INSTRUMENT
from tests.research_bars import START, bars, random_walk
from tests.test_research_direction_filters import day_rows

HALF = timedelta(seconds=30)
FIVE = timedelta(minutes=5)


def candles(rows: list[tuple[float, float, float, float, float]]) -> list[Candle]:
    return [
        Candle(START + i * HALF, HALF, o, h, low, c, v / 2, v / 2, 1)
        for i, (o, h, low, c, v) in enumerate(rows)
    ]


def write(root: Path, thirty: list[Candle]) -> None:
    store = CandleStore(root)
    for day in sorted({c.start.date() for c in thirty}):
        of_day = [c for c in thirty if c.start.date() == day]
        store.write(INSTRUMENT, of_day)
        store.write(INSTRUMENT, aggregate(of_day, FIVE))


def bot_phases(root: Path, thirty: list[Candle], skip: int = 0) -> dict[int, Any]:
    """Each 5-minute close's state as the bot reads it: `record` at each close, from the
    stores; `skip` closes first (a start in the middle of the day)."""
    write(root, thirty)
    stores = Stores(root, "BTC", INSTRUMENT)
    shadows = DirectionShadows(stores, BotJournal(root, "BTC"))
    fives = aggregate(thirty, FIVE)
    out = {}
    for five in fives[skip:]:
        d = playbook.decide(five, None, [], five.end)
        out[int(five.end.timestamp())] = shadows.record(five.end, five, d).phase
    return out


def test_the_bot_reads_the_study_s_phases_close_for_close(tmp_path: Path) -> None:
    rows = day_rows()
    study, _ = df.wyckoff(bars(rows), df.Fives.of(bars(rows)))
    mine = bot_phases(tmp_path, candles(rows))
    assert mine.keys() == study.keys()
    assert all(mine[k] == study[k] for k in study)
    phases = [mine[k].phase for k in sorted(mine)]
    assert "A" in phases and "B" in phases and "C" in phases  # the study's own test day


def test_the_same_on_several_days_and_a_start_in_the_middle_of_a_day(tmp_path: Path) -> None:
    rows = random_walk(2880 + 900, seed=3)  # a day, then 07:30 of the next
    study, _ = df.wyckoff(bars(rows), df.Fives.of(bars(rows)))
    whole = bot_phases(tmp_path / "whole", candles(rows))
    assert all(whole[k] == study[k] for k in study)
    later = bot_phases(tmp_path / "restart", candles(rows), skip=288 + 50)  # day 2, 04:10
    assert later and all(later[k] == study[k] for k in later)


def test_a_phase_reads_closed_candles_only() -> None:
    rows = day_rows()
    lab, cut = wy.Labeller(), 120  # the first 10 h
    full = df.wyckoff(bars(rows), df.Fives.of(bars(rows)))[0]
    part = df.wyckoff(bars(rows[: cut * 10]), df.Fives.of(bars(rows[: cut * 10])))[0]
    assert all(part[k] == full[k] for k in part)
    # the labeller itself: a close never reads a candle fed after it
    thirty = candles(rows)
    states = []
    for i, five in enumerate(aggregate(thirty, FIVE)[:cut]):
        for c in thirty[i * 10 : i * 10 + 10]:
            lab.bar(int(c.start.timestamp()), c.high, c.low, c.close, c.volume)
        states.append(lab.close(int(five.end.timestamp()), five.close, five.high, five.low))
    assert states == [full[int(f.end.timestamp())] for f in aggregate(thirty, FIVE)[:cut]]


def test_the_labeller_s_state_is_one_day_and_13_closes() -> None:
    rows = random_walk(2880 * 3, seed=5)
    thirty = candles(rows)
    lab = wy.Labeller()
    sizes = []
    for i, five in enumerate(aggregate(thirty, FIVE)):
        for c in thirty[i * 10 : i * 10 + 10]:
            lab.bar(int(c.start.timestamp()), c.high, c.low, c.close, c.volume)
        lab.close(int(five.end.timestamp()), five.close, five.high, five.low)
        assert len(lab.recent) <= wy.PHASE_A + 1
        if (i + 1) % 288 == 287:  # the day's last close but one
            sizes.append(len(lab.vol))
    width = wy.bin_width(thirty[0].close)
    for day, size in enumerate(sizes):
        of_day = thirty[day * 2880 : (day + 1) * 2880]
        span = int(max(c.high for c in of_day) // width) - int(min(c.low for c in of_day) // width)
        assert size <= span + 1  # the day's own bins, never the history's


def test_each_close_reads_only_the_candles_since_the_last(tmp_path: Path) -> None:
    """The per-tick cost (AGENTS.md rule 10): after the first close of a start (the day's
    candles, once), each 5-minute close reads the 30 s candles since the last one: ten."""
    rows = day_rows()
    thirty = candles(rows)
    write(tmp_path, thirty)
    stores = Stores(tmp_path, "BTC", INSTRUMENT)
    reads: list[tuple[timedelta, Any, Any, int]] = []
    real = stores.closed

    def spy(interval: timedelta, start: Any, now: Any) -> list[Candle]:
        found = real(interval, start, now)
        reads.append((interval, start, now, len(found)))
        return found

    stores.closed = spy  # type: ignore[method-assign]
    shadows = DirectionShadows(stores, BotJournal(tmp_path, "BTC"))
    fives = aggregate(thirty, FIVE)
    for five in fives[:200]:
        shadows.record(five.end, five, playbook.decide(five, None, [], five.end))
    thirties = [r for r in reads if r[0] == HALF]
    assert len(thirties) == 200
    assert all(n <= 10 for _, _, _, n in thirties[1:])
    assert all(now - start <= FIVE for _, start, now, _ in thirties[1:])
    later = [r for r in reads if r[0] == FIVE][1:]
    assert all(n <= 1 for _, _, _, n in later)
