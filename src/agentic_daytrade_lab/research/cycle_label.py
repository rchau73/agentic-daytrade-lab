"""#232: the halving cycle and the ETF era: a label for every day, for any study and report.

- *The halving clock:* the last halving on or before the day (2012-11-28, 2016-07-09,
  2020-05-11, 2024-04-20; the next is expected around 2028-04), the whole months since it, and
  the **cycle year** 1-4 (year k = the k-th 365.25 days after the halving).
- *The ETF era:* from 2024-01-11, the first trading day of the US spot BTC ETFs.
- *The market phase*, from BTC's daily close (00:00 UTC): the 200-day simple average of the
  closes (S) and the drawdown from the highest close so far (D; "deep" = 20 % or more, the usual
  bear-market line). Each day's **raw** phase is *bull* (close >= S, not deep), *bear* (close <
  S, deep), *correction* (close < S, not deep: a dip near the highs; or close >= S but deep
  right after a bull: a fast fall from the top still above the average) or *recovery* (close >=
  S, deep, after a bear: back above the average, still far from the high). The **phase**
  changes to a new raw phase only once that raw phase has held `CONFIRM_DAYS` (14) days in a
  row, so a week's dip does not flip it. Causal: a day's phase uses its close and earlier ones
  only, so a study of day d reads the phase of d - 1 (`known_at`), known at d's 00:00 UTC open.

**BTC's daily closes** (`<research root>/cycle/series=BTC_DAILY`, written by `adl-research
cycle`): the Binance spot 5-minute candles' close at 00:00 UTC (from 2020-12-21), and before
that the fetched history (FRED's Coinbase price CBBTCUSD, else Yahoo Finance's BTC-USD, from
2014-12). `load_labels` adds the markets job's newer 00:00 UTC closes (`cross_asset/BTC_UTC`), so
the weekly report's line (`week_line`) stays current between runs of the study.

**Fetching** (`fetch_history`): the Nasdaq-100, the S&P 500 and BTC's history, each from FRED's
public CSV first and, when FRED does not answer, Yahoo Finance's public chart (unofficial, as
#217's gold); one request a source, a generic User-Agent, a pause between, only for a series the
cycle store lacks (all of them with `refresh`). Read only: nothing in the bot reads this.
"""

import json
import logging
import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Literal

from agentic_daytrade_lab.research.cross_asset import (
    BTC_UTC,
    NEW_YORK,
    Closes,
    CrossAssetStore,
    Fetch,
    fetch_fred,
)

log = logging.getLogger(__name__)

HALVINGS = (date(2012, 11, 28), date(2016, 7, 9), date(2020, 5, 11), date(2024, 4, 20))
NEXT_HALVING = "~2028-04"
ETF_START = date(2024, 1, 11)
SMA_DAYS = 200
DEEP_DD = -20.0
"""% from the highest close: at least this far down is "deep" (the usual bear-market line)."""
CONFIRM_DAYS = 14
YEAR_DAYS = 365.25

Phase = Literal["bull", "correction", "bear", "recovery"]
PHASES: tuple[Phase, ...] = ("bull", "correction", "bear", "recovery")

BTC_DAILY = "BTC_DAILY"
BTC_HISTORY = "BTC_HISTORY"
"""BTC's daily price before the candles: FRED's Coinbase series (CBBTCUSD), else Yahoo's."""
EQUITIES = ("NASDAQ100", "SP500")
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
HISTORY_START = date(2014, 12, 1)
FETCH_PAUSE_S = 5.0
BINANCE_SOURCE = "binance BTCUSDT 5m (00:00 UTC)"

DAY_S = 86_400


# --------------------------------------------------------------------------- the label


def halving_of(day: date) -> date:
    """The last halving on or before `day`."""
    before = [h for h in HALVINGS if h <= day]
    if not before:
        raise ValueError(f"{day} is before the first halving in the table")
    return before[-1]


def months_since(start: date, day: date) -> int:
    """Whole calendar months from `start` to `day`."""
    months = (day.year - start.year) * 12 + day.month - start.month
    return months - 1 if day.day < start.day else months


def cycle_year(day: date) -> int:
    """1 for the first 365.25 days after the halving, 2 for the next, ..."""
    return int((day - halving_of(day)).days // YEAR_DAYS) + 1


def raw_phase(
    close: float, sma: float | None, drawdown_pct: float, phase: Phase | None = None
) -> Phase | None:
    """The day's raw phase. Above the average and deep below the high is a *recovery* when it
    comes after a bear (the confirmed `phase` is bear, recovery or unknown), else a *correction*
    (a fast fall from the top that has not yet crossed the average)."""
    if sma is None:
        return None
    deep = drawdown_pct <= DEEP_DD
    if close < sma:
        return "bear" if deep else "correction"
    if not deep:
        return "bull"
    return "recovery" if phase in (None, "bear", "recovery") else "correction"


@dataclass(frozen=True)
class CycleLabel:
    day: date
    close: float
    sma: float | None
    high: float
    drawdown_pct: float
    raw: Phase | None
    phase: Phase | None
    phase_since: date | None
    halving: date
    months: int
    cycle_year: int
    etf: bool

    @property
    def era(self) -> str:
        return "ETF era" if self.etf else "before the spot ETFs"

    def line(self) -> str:
        """The weekly report's line."""
        if self.phase is None:
            phase = "unknown (fewer than 200 daily closes)"
        else:
            since = f" since {self.phase_since}" if self.phase_since else ""
            where = "above" if self.sma is not None and self.close >= self.sma else "below"
            phase = (
                f"{self.phase}{since} (BTC {self.drawdown_pct:+.0f} % from its high of "
                f"{self.high:,.0f}, {where} its 200-day average)"
            )
        return (
            f"Cycle phase: {phase} · halving {self.halving} + {self.months} months, cycle year "
            f"{self.cycle_year} of 4 · {self.era} (as of the close of {self.day})"
        )


def labels(closes: Mapping[date, float]) -> dict[date, CycleLabel]:
    """Every day with a close (on or after the first halving), labelled from that close and
    the ones before it."""
    days = sorted(d for d, v in closes.items() if math.isfinite(v) and v > 0)
    values = [float(closes[d]) for d in days]
    out: dict[date, CycleLabel] = {}
    high = -math.inf
    phase: Phase | None = None
    since: date | None = None
    run: Phase | None = None
    run_len = 0
    total = 0.0
    for i, day in enumerate(days):
        close = float(values[i])
        high = max(high, close)
        total += close
        if i >= SMA_DAYS:
            total -= float(values[i - SMA_DAYS])
        sma = total / SMA_DAYS if i + 1 >= SMA_DAYS else None
        dd = (close / high - 1) * 100
        raw = raw_phase(close, sma, dd, phase)
        run, run_len = (run, run_len + 1) if raw == run else (raw, 1)
        if raw is not None and (phase is None or (raw != phase and run_len >= CONFIRM_DAYS)):
            phase, since = raw, day
        if day < HALVINGS[0]:
            continue
        out[day] = CycleLabel(
            day=day,
            close=close,
            sma=sma,
            high=high,
            drawdown_pct=dd,
            raw=raw,
            phase=phase,
            phase_since=since,
            halving=halving_of(day),
            months=months_since(halving_of(day), day),
            cycle_year=cycle_year(day),
            etf=day >= ETF_START,
        )
    return out


def known_at(labels_by_day: Mapping[date, CycleLabel], day: date) -> CycleLabel | None:
    """The label known at `day`'s 00:00 UTC open: the one of the day before (its close)."""
    return labels_by_day.get(day - timedelta(days=1))


def changes(labels_by_day: Mapping[date, CycleLabel]) -> list[tuple[date, Phase]]:
    """The confirmed phase's changes, oldest first."""
    out: list[tuple[date, Phase]] = []
    for day in sorted(labels_by_day):
        lab = labels_by_day[day]
        if lab.phase is not None and (not out or out[-1][1] != lab.phase):
            out.append((day, lab.phase))
    return out


# --------------------------------------------------------------------------- the store


class CycleStore(CrossAssetStore):
    """`<research root>/cycle/`: the 6-year FRED closes and BTC's daily closes, one Parquet file
    a series (the markets job's `cross_asset/` is left alone)."""

    @property
    def directory(self) -> Path:
        return self.root / "cycle"


@dataclass(frozen=True)
class Source:
    """A daily series: FRED's public CSV first; when FRED does not answer, Yahoo Finance's public
    chart (unofficial, as #217's gold), one request each."""

    series: str
    fred: str
    yahoo: str
    utc_days: bool
    """Yahoo's bars are UTC days (crypto) rather than New York trading days."""


SOURCES = (
    Source("NASDAQ100", "NASDAQ100", "^NDX", utc_days=False),
    Source("SP500", "SP500", "^GSPC", utc_days=False),
    Source(BTC_HISTORY, "CBBTCUSD", "BTC-USD", utc_days=True),
)


def parse_chart(text: str, today: date, utc_days: bool) -> Closes:
    """Yahoo's chart JSON: a bar's time is its day's start (New York, or UTC for crypto); the
    bar of today is still open and is left out."""
    body = json.loads(text)
    result = (body.get("chart") or {}).get("result") or []
    if not result:
        raise ValueError(f"chart: no data in the answer ({text[:60]!r})")
    chart = result[0]
    times = chart.get("timestamp") or []
    closes = chart["indicators"]["quote"][0].get("close") or []
    zone = UTC if utc_days else NEW_YORK
    out: Closes = {}
    for ts, close in zip(times, closes, strict=False):
        if close is None or not math.isfinite(float(close)):
            continue
        day = datetime.fromtimestamp(int(ts), zone).date()
        if day < today:
            out[day] = float(close)
    return out


def fetch_chart(fetch: Fetch, source: Source, start: date, today: date) -> Closes:
    first = int(datetime(start.year, start.month, start.day, tzinfo=UTC).timestamp())
    last = int(datetime(today.year, today.month, today.day, tzinfo=UTC).timestamp()) + DAY_S
    query = {"period1": str(first), "period2": str(last), "interval": "1d"}
    return parse_chart(fetch(CHART_URL.format(symbol=source.yahoo), query), today, source.utc_days)


def fetch_history(
    store: CycleStore,
    fetch: Fetch,
    today: date,
    refresh: bool = False,
    pause: Callable[[float], None] = time.sleep,
) -> list[str]:
    """The history (from 2014-12) of each series the store lacks (all of them with `refresh`):
    FRED, else Yahoo; one request a source, a pause between. Returns what could not be
    fetched."""
    missing: list[str] = []
    asked = 0
    for source in SOURCES:
        if store.read(source.series) and not refresh:
            continue
        attempts: list[tuple[str, Callable[[], Closes]]] = [
            (f"FRED {source.fred}", partial(fetch_fred, fetch, source.fred, HISTORY_START)),
            (
                f"Yahoo Finance {source.yahoo} (unofficial)",
                partial(fetch_chart, fetch, source, HISTORY_START, today),
            ),
        ]
        errors = []
        for name, get in attempts:
            if asked:
                pause(FETCH_PAUSE_S)
            asked += 1
            try:
                rows = get()
            except (RuntimeError, ValueError, KeyError) as error:
                log.warning("%s: %s", name, error)
                errors.append(f"{name}: {error}")
                continue
            store.merge(source.series, rows, name, replace=True)
            break
        else:
            missing.append(f"{source.series}: " + "; ".join(errors))
    return missing


def daily_closes(store: CycleStore, binance_utc: Closes) -> Closes:
    """BTC's daily closes: Binance's 00:00 UTC close where the candles have it, the fetched
    history (FRED's Coinbase price, else Yahoo's) before; stored as `BTC_DAILY`."""
    history = store.read(BTC_HISTORY)
    sources = store.sources(BTC_HISTORY)
    name = next(iter(sources.values()), "history")
    store.merge(BTC_DAILY, history, name, replace=True)
    store.merge(BTC_DAILY, binance_utc, BINANCE_SOURCE, replace=True)
    return store.read(BTC_DAILY)


def load_labels(research_root: Path) -> dict[date, CycleLabel]:
    """The labels from the stored daily closes, extended with the markets job's newer 00:00 UTC
    closes (`cross_asset/BTC_UTC`) where the cycle store stops."""
    stored = CycleStore(research_root).read(BTC_DAILY)
    newer = CrossAssetStore(research_root).read(BTC_UTC)
    last = max(stored) if stored else date.min
    merged = {**stored, **{d: v for d, v in newer.items() if d > last}}
    return labels(merged) if merged else {}


def week_line(research_root: Path, day: date) -> str:
    """The weekly report's cycle line for the week ending `day`."""
    try:
        by_day = load_labels(research_root)
    except (OSError, ValueError) as error:
        return f"Cycle phase: unknown ({error})"
    known = [d for d in by_day if d <= day]
    if not known:
        return "Cycle phase: unknown (no daily closes: run `adl-research cycle`)"
    return by_day[max(known)].line()
