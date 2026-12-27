"""`time_stop_all` (the owner's exits of 2026-12-24): every slice closes at market at the N-th
30 s close after its fill when that close is not in its favour, and is free of it once a close
is. On hand-made bars it fires, it does not, and the default replays as before."""

from dataclasses import replace
from datetime import timedelta

import pytest

from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import ReplayConfig
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars
from tests.research_bars import START, bars
from tests.test_research_owner_variants import breakout, fills, run, two_calls
from tests.test_research_playbook_replay import walls_row

Row = tuple[float, float, float, float, float]
THIRTY = timedelta(seconds=30)


def blip(first_close: float) -> Bars:
    """2 h flat at 45,700, a dip to 45,550, one bar up to 45,560 that closes at `first_close`
    (the first slice fills in it at 45,550.5), then 20 minutes flat at 45,549, below that fill."""
    rows: list[Row] = []
    price = 45_700.0
    rows += [(price, price + 2, price - 2, price, 1.0)] * 240
    for _ in range(10):
        o, price = price, price - 15
        rows.append((o, o, price, price, 1.0))
    rows.append((price, price + 10, price - 1, first_close, 1.0))
    rows += [(price - 1, price, price - 2, price - 1, 1.0)] * 40
    rows += [(price, price + 2, price - 2, price, 1.0)] * 200
    return bars(rows)


def by_label(out: ReplayRun, label: str) -> list[tuple[object, ...]]:
    return [f for f in fills(out) if f[8] == label]


def test_it_is_off_by_default_and_at_least_one() -> None:
    assert ReplayConfig().time_stop_all is None
    assert "time_stop_all" not in ReplayConfig().changed()
    with pytest.raises(ValueError):
        ReplayConfig(time_stop_all=0)


@pytest.mark.parametrize("n", [1, 2, 3])
def test_it_fires_without_a_move_in_favour(n: int) -> None:
    """The first slice fills at 45,550.5 in a bar closing at 45,550 and every close after is
    45,549: at its N-th close it closes at that close less a tick, taker, and the build ends."""
    out = run(blip(45_550.0), walls_row(START, POSITIVE), ReplayConfig(time_stop_all=n))
    base = run(blip(45_550.0), walls_row(START, POSITIVE))
    trade = out.filled[0]
    entry, stop = [f for f in trade.fills if f.label == trade.entries[0].label]
    assert entry.price == 45_550.5
    assert stop.kind == "time stop" and stop.time == entry.time + (n - 1) * THIRTY
    close = 45_550.0 if n == 1 else 45_549.0
    assert stop.price == close - 0.5
    assert stop.fee_btc == pytest.approx(0.0005 * stop.usd / stop.price)
    assert trade.ended.startswith("time stop")
    timed = [f for f in trade.fills if f.kind == "time stop"]
    assert trade.all_time_stops == len(timed) >= 1
    assert trade.all_time_stops_btc == pytest.approx(sum(f.pnl_btc for f in timed))
    assert trade.re_time_stops == 0
    assert not [f for t in base.filled for f in t.fills if f.kind == "time stop"]


def test_a_close_in_favour_frees_the_slice() -> None:
    """The same bars with the fill's bar closing at 45,555, above the fill: the later closes at
    45,549 do not stop that slice (the slices filled in the flat after it are stopped)."""
    out = run(blip(45_555.0), walls_row(START, POSITIVE), ReplayConfig(time_stop_all=3))
    trade = out.filled[0]
    first = trade.entries[0].label
    assert [f[3] for f in by_label(out, first)] == ["entry", "close"]
    stopped = {f.label for f in trade.fills if f.kind == "time stop"}
    assert stopped and first not in stopped
    assert trade.all_time_stops == len(stopped)


def test_in_favour_at_every_close_replays_as_the_default() -> None:
    """A straight rise from the dip: the trade's slice and its breakout add each close their
    fill's bar in its favour, so neither is time-stopped and the trade's fills are the
    default's (the trades later in the flat at the top are another matter)."""
    add = ReplayConfig(breakout_add=True)  # v3.35 (2026-12-27): the add is off by default
    base = run(breakout(), two_calls(START), add)
    first = base.filled[0].number
    assert len(base.filled[0].entries) == 2
    for n in (1, 2, 3):
        out = run(breakout(), two_calls(START), replace(add, time_stop_all=n))
        assert [f for f in fills(out) if f[0] == first] == [f for f in fills(base) if f[0] == first]
        assert out.filled[0].all_time_stops == 0


def test_the_default_reproduces_the_current_output() -> None:
    """None is the bot's: the same fills as a config that never names the option, and the
    report has no time-stop line and no sidecar keys for it."""
    for b, row in ((blip(45_550.0), walls_row(START)), (breakout(), two_calls(START))):
        assert fills(run(b, row, ReplayConfig(time_stop_all=None))) == fills(run(b, row))
    out = run(blip(45_550.0), walls_row(START))
    text, sidecar = ps.render_single(out, START.date(), START.date())
    assert "time stop on every slice" not in text
    assert "| time_stop_all | `None` |" in text
    assert "time_stop_all_slices" not in sidecar


def test_the_cli_and_the_report() -> None:
    p = cli._parser()
    args = p.parse_args(["playbook-replay", "--single", "--time-stop-all", "3",
                         "--runner-to-next-range"])  # fmt: skip
    cfg = cli.single_config(args)
    assert cfg.time_stop_all == 3 and cfg.runner_to_next_range
    assert cfg.name == "last exit to the next range + time stop on every slice at 3 closes"
    with pytest.raises(SystemExit):
        p.parse_args(["playbook-replay", "--single", "--time-stop-all", "0"])
    assert cli.main(["playbook-replay", "--time-stop-all", "2"]) == 2  # needs --single
    cfg = replace(ReplayConfig(time_stop_all=3), name="t")
    out = run(blip(45_550.0), walls_row(START, POSITIVE), cfg)
    text, sidecar = ps.render_single(out, START.date(), START.date())
    n = sum(t.all_time_stops for t in out.filled)
    btc = sum(t.all_time_stops_btc for t in out.filled)
    assert n > 0
    assert "| time_stop_all | **`3`** |" in text
    line = f"Slices closed by the time stop on every slice (3 closes): {n} ({btc:+.5f} BTC)."
    assert line in text
    assert sidecar["config"]["time_stop_all"] == 3
    assert sidecar["time_stop_all_slices"] == n
    assert sidecar["time_stop_all_btc"] == pytest.approx(btc)
