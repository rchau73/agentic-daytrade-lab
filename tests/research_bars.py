"""Small hand-made bar series for the research tests (never the real exports)."""

from datetime import UTC, datetime, timedelta

import numpy as np

from agentic_daytrade_lab.research.store import Bars

START = datetime(2026, 12, 14, tzinfo=UTC)  # a Monday, 00:00 UTC

Row = tuple[float, float, float, float, float]  # open, high, low, close, volume


def bars(
    rows: list[Row],
    start: datetime = START,
    seconds: int = 30,
    buy: list[float] | None = None,
) -> Bars:
    t0 = int(start.timestamp())
    arr = np.array(rows, dtype=np.float64).reshape(-1, 5)
    n = len(rows)
    b = np.array(buy, dtype=np.float64) if buy is not None else np.full(n, np.nan)
    return Bars(
        interval=timedelta(seconds=seconds),
        t=np.arange(n, dtype=np.int64) * seconds + t0,
        o=arr[:, 0].copy(),
        h=arr[:, 1].copy(),
        low=arr[:, 2].copy(),
        c=arr[:, 3].copy(),
        v=arr[:, 4].copy(),
        buy=b,
        sell=arr[:, 4] - b if buy is not None else np.full(n, np.nan),
    )


def flat(price: float, n: int, volume: float = 1.0) -> list[Row]:
    return [(price, price, price, price, volume)] * n


def random_walk(n: int, seed: int = 1, price: float = 45_000.0) -> list[Row]:
    rng = np.random.default_rng(seed)
    rows: list[Row] = []
    for _ in range(n):
        o = price
        path = o + np.cumsum(rng.normal(0, 6.0, 6))
        c = float(path[-1])
        h = float(max(o, path.max()))
        lo = float(min(o, path.min()))
        rows.append((o, h, lo, c, float(rng.lognormal(0, 0.8))))
        price = c
    return rows
