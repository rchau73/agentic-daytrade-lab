"""#204's study runs the shadow's own sweep definition on research bars: a made-up day where the
price falls 1.6 % from the open, sweeps its low and reclaims it, then rises through the ladder."""

from datetime import UTC, datetime, timedelta

import numpy as np

from agentic_daytrade_lab.research import sweep_reclaim as sr
from agentic_daytrade_lab.research.harness import context
from agentic_daytrade_lab.research.store import Bars

THIRTY_S = timedelta(seconds=30)
DAY1 = datetime(2026, 11, 20, tzinfo=UTC)


def bars(rows: list[tuple[float, float, float, float, float, float]]) -> Bars:
    """30 s bars from DAY1 on: (open, high, low, close, buy, sell)."""
    a = np.array(rows, dtype=np.float64)
    t = np.array([int((DAY1 + i * THIRTY_S).timestamp()) for i in range(len(rows))], np.int64)
    return Bars(
        THIRTY_S, t, a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4] + a[:, 5], a[:, 4], a[:, 5]
    )


def market_rows() -> tuple[list[tuple[float, float, float, float, float, float]], int]:
    rows = []
    price = 100_000.0
    for _ in range(2880):  # the previous day: flat
        rows.append((price, price + 10, price - 10, price, 50.0, 50.0))
    for _ in range(400):  # 00:00 → 03:20: down 1.6 %
        nxt = price - 4.0
        rows.append((price, price + 2, nxt - 2, nxt, 40.0, 60.0))
        price = nxt
    low = min(r[2] for r in rows[-5:])
    sweep_at = len(rows)
    rows.append((price, price + 5, low - 60, low + 40, 90.0, 60.0))  # sweep 6 bp, reclaim high
    price = low + 40
    for _ in range(600):  # then up
        nxt = price + 3.0
        rows.append((price, nxt + 2, price - 2, nxt, 60.0, 40.0))
        price = nxt
    return rows, sweep_at


def test_the_study_finds_the_sweep_and_trades_it_with_the_shadow_s_code() -> None:
    rows, sweep_at = market_rows()
    m = sr.Market("deribit-perp", [], context(bars(rows)))
    s = sr.settings_of(1.5, 3.0, 1.1)
    found = sr.detect_all(m, s)
    hits = [f for f in found if f.i == sweep_at]
    assert hits, [f.i for f in found][:5]
    sig = hits[0].signal
    assert sig.side == "buy" and "day extreme" in sig.types and sig.after == 0
    trades = sr.run_trades(m, s, sr.keep(found, 0.6, 1.1))
    assert trades and trades[0].signal == sig
    t = trades[0].trade
    assert t.initial_stop < sig.extreme and t.steps_done >= 1 and trades[0].r > 0
    # no look-ahead: the bars after the signal change nothing about it
    cut = sr.Market("deribit-perp", [], context(bars(rows[: sweep_at + 1])))
    again = [f for f in sr.detect_all(cut, s) if f.i == sweep_at]
    assert again and again[0].signal == sig
