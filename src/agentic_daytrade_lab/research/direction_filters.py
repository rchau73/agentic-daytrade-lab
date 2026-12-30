"""What tells the direction? Filters on the look-to decisions (study 3, the owner, 2026-12-30).

Study 1 (`research/direction.py`) found the look-to-buy and look-to-sell decisions right about
as often as a coin (buys 42 %, sells 51 %, random 50 %), and the direction following the month's
trend. This study tests, on **the same rows and the same outcome**, what could tell the
direction: the higher-timeframe trend (the PM's hypothesis) and the owner's insights of
2026-12-30. **Research only, no rule change (tier: none).** A change it suggests is tier 2: the
owner decides.

**The rows and the outcome are study 1's** (`direction.load_rows`, its cache): every 5-minute
close of the replay (kind `decision`, `blocked`: a buy the negative-gamma block refused, `none`),
and the live testnet signals. The outcome is study 1's `first_60`: one range width our way
before one against, within 60 minutes of the decision close, on 30 s bars. A filter keeps a row
(or stands aside), and may set a direction other than the rule's; the hit is then read from the
same raw barrier (`direction.hit_of`), the playbook outcome from the decided side's or the
opposite's (`pb_bp`, `pb_opp_bp`). Held out from `playbook_study.OOS_FROM` (2026-11-26).

**Universes.** `dec`: the decisions (the plain rule). `wall`: the decisions and the blocked
buys. `blocked`: the blocked buys alone. `range`: every 5-minute close inside a wall range (any
kind, one row per close: a decision first, then a blocked row, then a none row). Live: the
journaled signals only.

Pre-registered definitions (written and committed before any held-out figure was read)
--------------------------------------------------------------------------------------

Every input is known at the decision close: candles only once closed, levels as of then.
Missing data stays missing: a row without an input is left out of that filter's buckets, kept
unchanged by a drop filter, and stood aside by a filter that needs it to trade (`with-only`, a
signal alone): a filter never invents a signal.

**A. Higher-timeframe trend.** 1-hour and 4-hour bars aggregated from the Binance spot 30 s
candles (the research store; on the live days after the store ends, the monitor's perpetual
30 s candles: the basis, a few bp, is small against these distances), complete buckets only,
read once closed. Per timeframe: `sma200_bp` the decision close against the SMA 200 (bp),
`slope_bp` the SMA 200's change over the last 10 bars (1 h) or 6 bars (4 h) in bp of the close,
`ema_sma_bp` EMA 9 - SMA 20 in bp. The slope is **flat** when |slope| is under the in-sample
decisions' 33rd percentile of |slope| (per timeframe). Three trend definitions:
- `strict`: up when the close is above the SMA 200, the slope is up and not flat, and EMA 9 >
  SMA 20; down mirrored; otherwise **unclear**.
- `fast`: EMA 9 vs SMA 20 alone. `slow`: the close vs the SMA 200 alone.
Three policies on the decisions: `with-only` (keep only decisions in the trend's direction),
`no-against` (drop decisions against it, keep the unclear ones), `flip` (against the trend, take
the trend's direction). And the trend alone on every close in a range (`range`, strict).
That is 2 x 3 x 3 + 2 = 20 variants.

**B1. "If the trend is not clear, always assume a reverse."** With the strict trend unclear,
the wall's defence: buy at a put range, sell at a call range; with a clear trend, the trend's
direction (1 h, 4 h), on `wall`. And the defence alone on the unclear rows. 4 variants.

**B2. "Put walls on negative gamma can buy."** The blocked buys alone; merged with the
decisions; the blocked buys only when the 1 h strict trend is up. 3 variants. A simulation: the
live rule changes only by the owner's decision.

**B3. The sigma levels.** The day's sigma as the live recorder makes it (`data/sigma.py`): the
open (the first 30 s candle at 00:00 UTC) and the 0DTE at-the-money mark IV (the mean of the
call's and the put's IV at the strike nearest the underlying, the chain snapshot within 5
minutes after 00:00, the nearest expiry after it, as `walls_history.chains`): sd = open x IV /
sqrt(365); the levels open ± 1 and ± 2 sd. Live days have no copied chains: their sigma uses the
DVOL at 00:00 (the research precedent, `open_grid`), labelled. Per row, the nearest of the four
levels to the wall range: its distance from the range (0 when the level is inside it) in range
widths, and from the range's middle in bp. Buckets: widths < 0.5, 0.5-1, 1-2, >= 2 (per level,
1 sigma and 2 sigma); bp < 10, 10-25, 25-50, >= 50. Tested: the defence direction's hit rate per
bucket (`wall`). Variants: near sigma (within 1 width) take the defence (`wall`); keep only the
defence decisions near sigma (`dec`). 2 variants, 12 buckets.

**B4. Strong candles inside the range.** The decision's 5-minute candle (the one closing at the
decision): big body when |close - open| > 0.5 range width, big high-low when high - low > 0.5
width; its direction is its colour (none for a doji). On `range`: big body -> the candle's
direction; big high-low -> the candle's direction; small candles (high-low <= 0.5 width) -> the
candle's direction (the contrast). Interactions: (a) big body and an earlier rejection decision
the same UTC day, its close within one range width of this close, in the candle's direction;
(b) big body and an earlier "DOM refill" (the shadow detector's journaled sign: resting size hit
and refilled, the only iceberg-like record with history) the same day within one width, on the
candle's side (a refill on the bids for an up candle). The level memory's "iceberg?" marks are
read too; the DOM refills exist on the live days only (the backtest has no book), so (b) is
live only. On `dec`: a big body against the decision -> stand aside; -> follow the candle. 7
variants. The daily `wall_touches` summary is written at the day's end: reading it at a
decision would be look-ahead, so it is not used.

**B5. Wyckoff phases.** The box is the day's volume profile's value area (VPVR: the 30 s
candles' volume since 00:00 UTC spread evenly over each high-low, bins of `volume_profile.
bin_width`, 70 % around the POC, as `data/volume_profile.py`), rebuilt at each 5-minute close
from the candles closed by then, from 01:00 UTC (12 candles). At each close:
- **D/E** (markup or markdown): the last 3 closes all above the high (below the low) of the
  value area as it stood at the close before the first of them (the day's profile follows a
  trend, so the box is frozen there); the range episode ends.
- Inside the box: an episode starts at the first close inside after a D/E or the day's first
  box. **A** (stopping action): the first 12 closes (1 h) of an episode that began after a trend
  leg (the close moved at least half the box's width in the 12 closes before the episode
  began).
  **C** (spring / upthrust): from 12 closes into the episode, a close inside after one of the
  last 3 candles traded more than 0.1 box width below the low (a spring) or above the high (an
  upthrust), not both. **B**: the rest of the episode.
- **outside**: a close outside the box with fewer than 3 in a row.
The false-breakout rate: a candle, in phase A or B, that trades beyond the box (as it stood at
the close before) is false when the close 3 candles later (15 min) is not beyond the broken
edge. Reported: the hit rate by phase (decisions, and the defence direction), the false-breakout
rate in A and B, and the springs (buy) and upthrusts (sell) on `range`. Variants: stand aside in
phase A (`dec`); trade the C events (`range`). 2 variants. The events are saved for the entry
study; no entry is optimised here.

**B6.1 DXY.** The 15-minute DXY: EMA 9 above SMA 20 is a DXY uptrend -> BTC down (a sell); below
-> a buy. **B6.2 Nasdaq.** The 5-minute Nasdaq 100: close > EMA 9 > SMA 20 an uptrend, mirrored a
downtrend, otherwise mixed; with buyers' aggression (BTC's taker buy volume in the decision's
5-minute candle at least 1.2 x the sell volume, the gate's margin; missing where the bars have no
aggressor side) -> a buy; mirrored a sell. Source: the TradingView history (the owner's choice:
`TVC:DXY` 15 min, `CME_MINI:NQ1!` 5 min) when its files are in `research-data/xmarkets-tv/`; until
then the live cross-asset recorder's days (from 2026-12-27: Binance's tokenized QQQ index in the
US cash session, and EURUSD's index price inverted as a DXY proxy in FX hours), labelled live and
thin. The state used is the last slot closed at or before the decision, and only if it is that
slot (a market closed is missing). Variants: the DXY alone (`range`); keep the decisions that
agree / drop those against (`dec`); flip against; the Nasdaq alone; the Nasdaq with aggression
(`range`); drop the decisions against the Nasdaq with aggression (`dec`). 6 variants.

**B6.3 Wait for volatility.** Five parts, each a flag from the in-sample decisions' terciles
(the #417 plan's method; #417 is not built, so this builds on study 1's SMA 200 fields):
|close - 5 min SMA 200| in the lowest third; |close - 30 s SMA 200| in the lowest third; EMA 9 /
SMA 20 crossings in the last 12 five-minute candles >= 2 (the PRD's lateral market rule); the
5-minute volume against the mean of the 14 before it in the lowest third; the ATR 14 (5 min,
the mean true range) against its median over the day before in the lowest third. The chop score
is the number of flags (0-5); **wait** when it is 3 or more. Tested: the hit rate and the share
of "neither" in wait vs the rest; the variant skips wait (`dec`). 1 variant, 6 + 2 buckets.

**B7. The VIX leads BTC at its major turns** (the owner, added 2026-12-30, pre-registered before
any held-out figure of it was read). The VIX's 5-minute closes in its trading hours (a missing
bar is missing); BTC's 5-minute candles are the decisions' (`Fives`). Source: TradingView's
`TVC:VIX` (`research-data/xmarkets-tv/TVC_VIX-5m.json`: per 2 h bar `t`, fields `p0..p7`, each 3
closes in hundredths, `a * 1e8 + b * 1e4 + c`, the oldest first, 0 missing) when it arrives; until
then the only intraday VIX on this machine is the cross-asset recorder's **UVXY** (a leveraged
ETF on VIX futures, Binance's index, US cash session, from 2026-12-27): a proxy, live and thin.
The tvbars store has no VIX bar yet (the monitor's macro pane still waits for its alerts).
- **7a lead-lag:** the Pearson correlation of the VIX's 5-minute log return at a close with
  BTC's 5-minute log return L bars later, L from -6 to +6 (-30 to +30 min; L > 0: the VIX leads),
  over the VIX's bars only, no return across a missing bar. The peak lag is the most negative
  correlation; its interval and the correlation's from a by-day bootstrap. Overall, then calm
  and volatile closes (BTC's realised volatility, the standard deviation of its last 12
  five-minute returns, under or over its median).
- **7b the turns:** a VIX pivot is a 5-minute close above (a peak) or below (a trough) the 2
  closes on each side, **confirmed** 2 bars later (10 min). Its size: the % move from the
  previous opposite pivot. Major, mid and secondary: the terciles of the sizes (the in-sample
  pivots; live-only: the live pivots, labelled). Also bucketed by whether its 15-minute bucket is
  a 15-minute pivot of the same kind (2 on each side, the 15-minute closes). BTC's turns: 5-minute
  swing lows and highs, 2 bars each side (the outcome, read with hindsight). Per bucket: the share
  of VIX pivots followed by the opposite BTC turn (a peak by a BTC low) within 15 minutes of the
  **confirmation** (tradable); within 15 minutes of the pivot bar (descriptive); the share where
  BTC turned in the 15 minutes **before** the VIX's pivot bar (the VIX late); the median lag of the
  nearest opposite BTC turn within ±15 min (BTC - VIX, minutes: > 0 the VIX led); and the base rate
  of the same shares at random in-hours times (200 seeded draws of the same counts).
- **7c the filter:** at a decision, the last major VIX pivot confirmed in the 15 minutes before
  it: a peak -> buy, a trough -> sell. Alone on `range`; drop the decisions against it; flip
  against it (`dec`). 3 variants; the usual intervals and candidate rule.

**The comparison.** For every variant, in sample, held out and live apart: the hit rate (Wilson,
by-day bootstrap), n, the share of its universe kept, the hit of a seeded coin on the same kept
rows, the one-slice playbook outcome net of fees (study 1's), and the difference to the plain
rule (all decisions, their own direction, the same sample) with a by-day paired bootstrap
interval. **Candidate to change:** the held-out difference's by-day interval above 0, the
in-sample difference above 0 too, and n >= 30 held out. Otherwise **watch** (better than the
plain rule in at least one half) or **no**. Buckets under 30 are flagged thin.

**The combination** (fixed before the run): the keep/drop filters on `dec` whose in-sample
by-day interval of the difference is above 0 are combined with AND; if none qualifies, the three
best by the in-sample difference (n >= 30). The same, then with the best in-sample flip
variant's direction. Read once on the held-out days.
"""

import json
import math
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.sigma import day_sigma
from agentic_daytrade_lab.data.volume_profile import bin_width
from agentic_daytrade_lab.research import direction as di
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.direction import DecisionRow
from agentic_daytrade_lab.research.store import BINANCE_SPOT, DERIBIT_PERP, Bars, ResearchStore
from agentic_daytrade_lab.research.store import aggregate as aggregate_bars
from agentic_daytrade_lab.research.wall_magnet import wilson

KEY = "direction-filters"
ROWS_SCHEMA = 1
"""The saved rows' format version (study 1's columns, then `Features`)."""
MIN_N = 30
BOOT = 1000
SEED = 2026_12_30
THIRTY = timedelta(seconds=30)
FIVE = timedelta(minutes=5)
HOUR = timedelta(hours=1)
FOUR = timedelta(hours=4)
HTF_WARM_DAYS = 50
"""The 4 h SMA 200 needs 800 hours (33 days) of bars before the first decision."""
SLOPE_BARS = {"1h": 10, "4h": 6}
BIG = 0.5
"""The owner's strong candle: over 50 % of the range's width."""
AGGRESSION = 1.2
"""Buyers' aggression: the buy volume at least this times the sell volume (the gate's margin)."""
WY_BOX_MIN = 12
WY_PHASE_A = 12
WY_BEYOND = 0.1
WY_TREND_CLOSES = 3
WY_LEG = 0.5
WY_FALSE_AFTER = 3
CHOP_WAIT = 3
LOAD = 6.0
TV_DIR = "xmarkets-tv"
TV_DXY = "TVC_DXY-15m.json"
TV_NQ = "CME_MINI_NQ1-5m.json"
TV_BAR = 7200
"""A TradingView code covers a 2 h bar: 8 slots of 15 min (DXY), 24 of 5 min (NQ1!)."""
LIVE_XM_FIRST = date(2026, 12, 27)

BUY, SELL = "buy", "sell"
UP, DOWN, MIXED = "up", "down", "mixed"


# --------------------------------------------------------------------------- indicators


def sma(x: np.ndarray, n: int) -> np.ndarray:
    """The mean of the last n values (NaN before n, and wherever one of them is NaN)."""
    return di.rolling_mean(np.asarray(x, dtype=np.float64), n)


def ema(x: np.ndarray, n: int) -> np.ndarray:
    """EMA (alpha 2 / (n + 1)) seeded with the SMA of its first n values; NaN before."""
    x = np.asarray(x, dtype=np.float64)
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    a = 2.0 / (n + 1)
    v = float(np.mean(x[:n]))
    out[n - 1] = v
    for i in range(n, len(x)):
        v = a * float(x[i]) + (1 - a) * v
        out[i] = v
    return out


def last_closed(ends: Sequence[int] | np.ndarray, now: int) -> int:
    """The index of the last bar whose end is at or before `now` (-1: none)."""
    return int(np.searchsorted(np.asarray(ends), now, side="right")) - 1


def _f(x: Any) -> float | None:
    if x is None:
        return None
    v = float(x)
    return v if math.isfinite(v) else None


# --------------------------------------------------------------------------- A: the trend


@dataclass(frozen=True)
class Frame:
    """One timeframe's closed bars and their averages (end times, epoch s)."""

    end: np.ndarray
    close: np.ndarray
    sma200: np.ndarray
    ema9: np.ndarray
    sma20: np.ndarray
    slope_bars: int

    @staticmethod
    def of(bars: Bars, interval: timedelta, slope_bars: int) -> "Frame":
        big, _ = aggregate_bars(bars, interval)
        c = big.c.astype(np.float64)
        return Frame(
            big.t + int(interval.total_seconds()),
            c,
            sma(c, 200),
            ema(c, 9),
            sma(c, 20),
            slope_bars,
        )

    def at(self, now: int, close: float) -> tuple[float | None, float | None, float | None]:
        """(close vs SMA 200 bp, the SMA 200's slope bp, EMA 9 - SMA 20 bp) as of `now`."""
        k = last_closed(self.end, now)
        if k < 0:
            return None, None, None
        s = _f(self.sma200[k])
        j = k - self.slope_bars
        slope = None
        if s is not None and j >= 0 and math.isfinite(self.sma200[j]):
            slope = (s - float(self.sma200[j])) / close * 1e4
        e, m = _f(self.ema9[k]), _f(self.sma20[k])
        gap = None if e is None or m is None else (e - m) / close * 1e4
        return (None if s is None else (close - s) / close * 1e4), slope, gap


def trend_label(
    kind: str, side_bp: float | None, slope_bp: float | None, gap_bp: float | None, flat: float
) -> str | None:
    """`strict`, `fast` or `slow` (module docstring): up, down, unclear; None: not known."""
    if kind == "fast":
        return None if gap_bp is None else UP if gap_bp > 0 else DOWN
    if kind == "slow":
        return None if side_bp is None else UP if side_bp > 0 else DOWN
    if side_bp is None or slope_bp is None or gap_bp is None:
        return None
    if abs(slope_bp) >= flat:
        if side_bp > 0 and slope_bp > 0 and gap_bp > 0:
            return UP
        if side_bp < 0 and slope_bp < 0 and gap_bp < 0:
            return DOWN
    return "unclear"


# --------------------------------------------------------------------------- 5-minute candles


@dataclass(frozen=True)
class Fives:
    """The 5-minute candles the decisions were made on, as arrays, and their averages."""

    end: np.ndarray
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray
    v: np.ndarray
    buy: np.ndarray  # NaN: no aggressor side (Binance spot days)
    sell: np.ndarray
    ema9: np.ndarray
    sma20: np.ndarray
    sma200: np.ndarray
    atr14: np.ndarray

    @staticmethod
    def of(bars: Bars) -> "Fives":
        five, _ = aggregate_bars(bars, FIVE)
        c = five.c.astype(np.float64)
        prev = np.r_[np.nan, c[:-1]]
        tr = np.nanmax(
            np.vstack([five.h - five.low, np.abs(five.h - prev), np.abs(five.low - prev)]), axis=0
        )
        return Fives(
            five.t + 300,
            five.o,
            five.h,
            five.low,
            c,
            five.v,
            five.buy,
            five.sell,
            ema(c, 9),
            sma(c, 20),
            sma(c, 200),
            sma(tr, 14),
        )

    def index(self, now: int) -> int:
        """The candle closing exactly at `now`, else -1."""
        k = last_closed(self.end, now)
        return k if k >= 0 and int(self.end[k]) == now else -1

    def chop_parts(self, k: int) -> dict[str, float | int | None]:
        """B6.3's raw parts at candle k (no thresholds here)."""
        out: dict[str, float | int | None] = {
            "x_ema_sma_12": None,
            "gap_ema_sma_bp": None,
            "vol_ratio": None,
            "atr_ratio": None,
        }
        if k < 0:
            return out
        a = k - 12
        if a >= 0:
            gap = (self.ema9[a : k + 1] - self.sma20[a : k + 1]) / self.c[a : k + 1] * 1e4
            if np.all(np.isfinite(gap)):
                s = np.sign(gap)
                s = s[s != 0]
                out["x_ema_sma_12"] = int(np.sum(s[1:] != s[:-1])) if len(s) > 1 else 0
                out["gap_ema_sma_bp"] = float(np.mean(np.abs(gap)))
        if k >= 14:
            base = float(np.mean(self.v[k - 14 : k]))
            if base > 0:
                out["vol_ratio"] = float(self.v[k]) / base
        if k >= 288 and math.isfinite(self.atr14[k]):
            med = np.nanmedian(self.atr14[k - 288 : k])
            if math.isfinite(med) and med > 0:
                out["atr_ratio"] = float(self.atr14[k] / med)
        return out


# --------------------------------------------------------------------------- B3: sigma


def chain_sigma_iv(rows: Iterable[Mapping[str, Any]], midnight: datetime) -> float | None:
    """The 0DTE ATM mark IV at the snapshot within 5 min after `midnight` (`data/sigma.atm_iv`:
    the strike nearest the underlying, ties to the lower, the mean of the positive IVs)."""
    snap = [r for r in rows if midnight <= r["time"] < midnight + timedelta(minutes=5)]
    if not snap:
        return None
    at = min(r["time"] for r in snap)
    snap = [r for r in snap if r["time"] == at and r["expiry"] > at]
    if not snap:
        return None
    exp = min(r["expiry"] for r in snap)
    snap = [r for r in snap if r["expiry"] == exp]
    spot = float(snap[-1]["underlying_price"])
    strike = min({float(r["strike"]) for r in snap}, key=lambda s: (abs(s - spot), s))
    ivs = [
        float(r["iv"])
        for r in snap
        if float(r["strike"]) == strike
        and r["iv"] is not None
        and math.isfinite(float(r["iv"]))
        and float(r["iv"]) > 0
    ]
    return sum(ivs) / len(ivs) if ivs else None


def day_open(bars: Bars, day: date) -> float | None:
    """The open of the first 30 s bar starting in [00:00, 00:01) UTC (`data/sigma.candle_open`)."""
    a = int(ps._midnight(day).timestamp())
    i = int(np.searchsorted(bars.t, a))
    if i < len(bars) and bars.t[i] < a + 60 and bars.v[i] > 0:
        return float(bars.o[i])
    return None


@dataclass(frozen=True)
class SigmaDay:
    open: float
    sd: float
    source: str  # "atm-iv" (as the live recorder) or "dvol" (the live days' proxy)

    def levels(self) -> dict[int, float]:
        return {k: self.open + k * self.sd for k in (-2, -1, 1, 2)}


def sigma_place(
    s: SigmaDay | None, lo: float | None, hi: float | None, close: float
) -> tuple[int | None, float | None, float | None]:
    """(the nearest level's k, the range's distance to it in widths, the middle's in bp)."""
    if s is None or lo is None or hi is None or hi <= lo:
        return None, None, None
    mid, w = (lo + hi) / 2, hi - lo
    best = min(s.levels().items(), key=lambda kv: abs(kv[1] - mid))
    k, lv = best
    d = 0.0 if lo <= lv <= hi else min(abs(lv - lo), abs(lv - hi))
    return k, d / w, abs(mid - lv) / close * 1e4


# --------------------------------------------------------------------------- B5: Wyckoff


def value_area(vol: np.ndarray, share: float = 0.70) -> tuple[int, int, int] | None:
    """(low bin, high bin, POC bin) as `data/volume_profile.value_area` (above on a tie)."""
    total = float(vol.sum())
    if total <= 0:
        return None
    i = int(np.argmax(vol))
    lo = hi = i
    held = float(vol[i])
    goal = share * total
    n = len(vol)
    while held < goal - 1e-12 and (lo > 0 or hi < n - 1):
        up = float(vol[hi + 1]) if hi < n - 1 else -1.0
        down = float(vol[lo - 1]) if lo > 0 else -1.0
        if up >= down:
            hi += 1
            held += up
        else:
            lo -= 1
            held += down
    return lo, hi, i


@dataclass
class WyState:
    phase: str  # "A", "B", "C", "D/E up", "D/E down", "outside", "none"
    event: str | None  # "spring", "upthrust"
    val: float | None
    vah: float | None
    poc: float | None
    age: int | None


def wyckoff(bars: Bars, fives: Fives) -> tuple[dict[int, WyState], list[tuple[str, bool]]]:
    """Each 5-minute close's phase (module docstring), keyed by the close's epoch, and the break
    attempts in A and B: (phase, false)."""
    states: dict[int, WyState] = {}
    t30 = bars.t
    day_of = fives.end // 86400 - ((fives.end % 86400) == 0)  # a close at 00:00 ends the day before
    boxes: list[tuple[float, float] | None] = [None] * len(fives.end)
    phases: list[str] = ["none"] * len(fives.end)
    for d in np.unique(day_of):
        ks = np.flatnonzero(day_of == d)
        a, b = int(d) * 86400, int(d) * 86400 + 86400
        i0, i1 = int(np.searchsorted(t30, a)), int(np.searchsorted(t30, b))
        if i1 - i0 < 10:
            continue
        w = bin_width(float(bars.c[i0]))
        base = math.floor(float(np.min(bars.low[i0:i1])) / w)
        top = math.floor(float(np.max(bars.h[i0:i1])) / w)
        vol = np.zeros(top - base + 1)
        nxt = i0
        episode: int | None = None
        has_a = False
        for j, k_ in enumerate(ks):
            k = int(k_)
            end = int(fives.end[k])
            while nxt < i1 and t30[nxt] + 30 <= end:
                v, lo_p, hi_p = float(bars.v[nxt]), float(bars.low[nxt]), float(bars.h[nxt])
                if v > 0:
                    lo, hi = math.floor(lo_p / w) - base, math.floor(hi_p / w) - base
                    if lo == hi or hi_p <= lo_p:
                        vol[lo] += v
                    else:
                        edges = (np.arange(lo, hi + 2) + base) * w
                        ov = np.minimum(hi_p, edges[1:]) - np.maximum(lo_p, edges[:-1])
                        vol[lo : hi + 1] += v * np.clip(ov, 0, None) / (hi_p - lo_p)
                nxt += 1
            if j + 1 < WY_BOX_MIN:
                states[end] = WyState("none", None, None, None, None, None)
                continue
            va = value_area(vol)
            if va is None:
                states[end] = WyState("none", None, None, None, None, None)
                continue
            val, vah, poc = (base + va[0]) * w, (base + va[1] + 1) * w, (base + va[2] + 0.5) * w
            boxes[k] = (val, vah)
            width = vah - val
            c = float(fives.c[k])
            last3 = fives.c[max(0, k - WY_TREND_CLOSES + 1) : k + 1]
            event = None
            frozen = boxes[k - WY_TREND_CLOSES] if k >= WY_TREND_CLOSES else None
            if frozen is not None and len(last3) == WY_TREND_CLOSES and np.all(last3 > frozen[1]):
                phase, episode = "D/E up", None
            elif frozen is not None and len(last3) == WY_TREND_CLOSES and np.all(last3 < frozen[0]):
                phase, episode = "D/E down", None
            elif val <= c <= vah:
                if episode is None:
                    episode = int(k)
                    before = k - WY_PHASE_A
                    has_a = bool(before >= 0 and abs(c - float(fives.c[before])) >= WY_LEG * width)
                age = int(k) - episode
                lows = fives.low[max(0, k - 2) : k + 1]
                highs = fives.h[max(0, k - 2) : k + 1]
                below = bool(np.any(lows < val - WY_BEYOND * width))
                above = bool(np.any(highs > vah + WY_BEYOND * width))
                if age >= WY_PHASE_A and below != above:
                    phase, event = "C", "spring" if below else "upthrust"
                elif age < WY_PHASE_A and has_a:
                    phase = "A"
                else:
                    phase = "B"
            else:
                phase = "outside"
            phases[k] = phase
            states[end] = WyState(
                phase, event, val, vah, poc, None if episode is None else int(k) - episode
            )
    breaks: list[tuple[str, bool]] = []
    n = len(fives.end)
    for k in range(1, n - WY_FALSE_AFTER):
        box = boxes[k - 1]
        if phases[k - 1] not in ("A", "B") or box is None:
            continue
        if fives.end[k + WY_FALSE_AFTER] - fives.end[k] != WY_FALSE_AFTER * 300:
            continue
        val, vah = box
        later = float(fives.c[k + WY_FALSE_AFTER])
        if fives.h[k] > vah and not fives.low[k] < val:
            breaks.append((phases[k - 1], not later > vah))
        elif fives.low[k] < val and not fives.h[k] > vah:
            breaks.append((phases[k - 1], not later < val))
    return states, breaks


# --------------------------------------------------------------------------- B6: cross-asset


@dataclass(frozen=True)
class Slots:
    """A market's states per slot (end times, epoch s): `stacked` 2 up (close > EMA 9 > SMA 20),
    0 down, 1 mixed; `ema_up` 1 when EMA 9 > SMA 20, 0 below; -1 missing in both."""

    end: np.ndarray
    stacked: np.ndarray
    ema_up: np.ndarray
    slot: int
    source: str

    def at(self, now: int) -> tuple[int | None, int | None]:
        """The last slot closed at or before `now`, if it is the slot that just closed."""
        k = last_closed(self.end, now)
        if k < 0 or now - int(self.end[k]) >= self.slot:
            return None, None
        s, e = int(self.stacked[k]), int(self.ema_up[k])
        return (None if s < 0 else s), (None if e < 0 else e)


def digits(code: int, base: int, n: int) -> list[int]:
    """`code`'s n base-`base` digits, the most significant (the oldest slot) first."""
    if code < 0 or code >= base**n:
        raise ValueError(f"code {code} has more than {n} base-{base} digits")
    return [(code // base ** (n - 1 - i)) % base for i in range(n)]


def decode_tv(body: Any, slot: int, source: str) -> Slots:
    """The PM's TradingView format (2026-12-30): per 2 h bar `t` (start, epoch s, UTC),
    `stacked_base4` (2 up, 0 down, 1 mixed, 3 missing) and `ema_gt_sma_base3` (1 above, 0 below,
    2 missing), one digit per slot, the oldest first. A list of bars, or `{"bars": [...]}`."""
    bars = body.get("bars", []) if isinstance(body, dict) else body
    n = TV_BAR // slot
    by: dict[int, tuple[int, int]] = {}
    for b in bars:
        t0 = int(b["t"])
        st = digits(int(b["stacked_base4"]), 4, n)
        em = digits(int(b["ema_gt_sma_base3"]), 3, n)
        for i in range(n):
            by[t0 + (i + 1) * slot] = (-1 if st[i] == 3 else st[i], -1 if em[i] == 2 else em[i])
    ends = sorted(by)
    return Slots(
        np.array(ends, dtype=np.int64),
        np.array([by[e][0] for e in ends], dtype=np.int64),
        np.array([by[e][1] for e in ends], dtype=np.int64),
        slot,
        source,
    )


def slots_of_closes(
    starts: Sequence[int], closes: Sequence[float | None], slot: int, source: str
) -> Slots:
    """The same states from closes on a regular grid (None: missing, or the market closed),
    the averages over the present closes only (a chart without the closed hours)."""
    keep = [(s, c) for s, c in zip(starts, closes, strict=True) if c is not None]
    x = np.array([c for _, c in keep], dtype=np.float64)
    e9, s20 = ema(x, 9), sma(x, 20)
    present = {s: i for i, (s, _) in enumerate(keep)}
    st, em = [], []
    for s in starts:
        i = present.get(s)
        if i is None or not (math.isfinite(e9[i]) and math.isfinite(s20[i])):
            st.append(-1)
            em.append(-1)
            continue
        c, e, m = x[i], e9[i], s20[i]
        st.append(2 if c > e > m else 0 if c < e < m else 1)
        em.append(1 if e > m else 0)
    return Slots(
        np.array([s + slot for s in starts], dtype=np.int64),
        np.array(st, dtype=np.int64),
        np.array(em, dtype=np.int64),
        slot,
        source,
    )


def bucket_closes(
    minutes: Sequence[Mapping[str, Any]], slot: int, invert: bool, session: str
) -> tuple[list[int], list[float | None]]:
    """The monitor's 1-minute cross-asset bars to `slot` closes: a bucket's close is its last
    minute's index close (missing when that minute is, or out of `session`: us_cash, fx_hours)."""
    by: dict[int, Mapping[str, Any]] = {}
    for m in minutes:
        by[int(di._iso(m["start"]).timestamp())] = m
    if not by:
        return [], []
    a = min(by) - min(by) % slot
    b = max(by) - max(by) % slot + slot
    starts = list(range(a, b, slot))
    closes: list[float | None] = []
    for s in starts:
        bar = by.get(s + slot - 60)
        c = None if bar is None or not bar.get(session) else _f(bar.get("index_close"))
        if c is not None and invert:
            c = 1.0 / c
        closes.append(c)
    return starts, closes


def fetch_xmarkets(
    cache: Path, symbol: str, first: date, last: date, url: str, say: Callable[[str], None]
) -> list[dict[str, Any]]:
    """The live recorder's 1-minute bars from the monitor (GET, localhost), a day at a time,
    cached; today and yesterday again."""
    import httpx

    folder = cache / "xmarkets"
    folder.mkdir(parents=True, exist_ok=True)
    fresh = date.today() - timedelta(days=1)
    out: list[dict[str, Any]] = []
    day = first
    while day <= last:
        p = folder / f"{symbol}-{day}.json"
        if not p.exists() or day >= fresh:
            a = ps._midnight(day)
            try:
                body = httpx.get(
                    f"{url}/api/xmarkets",
                    timeout=60,
                    params={
                        "symbol": symbol,
                        "interval": "1m",
                        "from": a.isoformat(),
                        "to": (a + timedelta(days=1)).isoformat(),
                    },
                ).json()
            except (httpx.HTTPError, ValueError) as e:
                say(f"the monitor's /api/xmarkets is not reachable ({e}): {symbol} {day} missing")
                day += timedelta(days=1)
                continue
            write_text(p, json.dumps(body.get("bars") or []))
            time.sleep(0.3)
        out += json.loads(p.read_text())
        day += timedelta(days=1)
    return out


# --------------------------------------------------------------------------- B7: the VIX


TV_VIX = "TVC_VIX-5m.json"
VIX_N = 2
"""A VIX or BTC 5-minute pivot needs this many bars on each side (confirmed 10 min later)."""
VIX_WINDOW = 15 * 60
VIX_LAGS = tuple(range(-6, 7))
VIX_DRAWS = 200


def decode_vix(body: Any) -> tuple[list[int], list[float | None]]:
    """The PM's VIX format: per 2 h bar `t`, `p0..p7` each 3 closes in hundredths (`a * 1e8 +
    b * 1e4 + c`, the oldest first; 0 is no bar). Returns 5-minute slot starts and closes."""
    bars = body.get("bars", []) if isinstance(body, dict) else body
    by: dict[int, float | None] = {}
    for b in bars:
        t0 = int(b["t"])
        for k in range(8):
            p = int(b[f"p{k}"])
            if p < 0 or p >= 10**12:
                raise ValueError(f"p{k} {p}: not three 4-digit closes")
            for j, v in enumerate((p // 10**8, (p // 10**4) % 10**4, p % 10**4)):
                by[t0 + 300 * (3 * k + j)] = v / 100 if v else None
    starts = sorted(by)
    return starts, [by[s] for s in starts]


@dataclass(frozen=True)
class Pivot:
    kind: str  # "peak" or "trough"
    at: int  # the pivot bar's close (epoch s)
    confirmed: int  # its close plus VIX_N bars
    size_pct: float | None  # the move from the previous opposite pivot, %
    is15: bool | None


def _swings(x: np.ndarray, n: int, high: bool) -> list[int]:
    out = []
    for i in range(n, len(x) - n):
        w = x[i - n : i + n + 1]
        if not np.all(np.isfinite(w)):
            continue
        others = np.r_[w[:n], w[n + 1 :]]
        if (high and x[i] > others.max()) or (not high and x[i] < others.min()):
            out.append(i)
    return out


def vix_pivots(starts: Sequence[int], closes: Sequence[float | None]) -> list[Pivot]:
    """The VIX's causal 5-minute pivots on a regular grid (missing closes break a pivot)."""
    if not starts:
        return []
    t0 = starts[0] - starts[0] % 300
    n = (starts[-1] - t0) // 300 + 1
    x = np.full(n, np.nan)
    for s, c in zip(starts, closes, strict=True):
        if c is not None:
            x[(s - t0) // 300] = c
    ends = t0 + 300 * (np.arange(n) + 1)
    # 15 minutes: the close of each bucket's last 5-minute bar
    q0 = t0 - t0 % 900
    m = (int(ends[-1]) - q0) // 900 + 1
    x15 = np.full(m, np.nan)
    for i in range(n):
        if (int(ends[i]) - q0) % 900 == 0:
            x15[(int(ends[i]) - q0) // 900 - 1] = x[i]
    p15 = {("peak", i) for i in _swings(x15, VIX_N, True)}
    p15 |= {("trough", i) for i in _swings(x15, VIX_N, False)}
    marks = sorted(
        [(i, "peak") for i in _swings(x, VIX_N, True)]
        + [(i, "trough") for i in _swings(x, VIX_N, False)]
    )
    out = []
    last: dict[str, float] = {}
    for i, kind in marks:
        other = "trough" if kind == "peak" else "peak"
        prev = last.get(other)
        size = None if prev is None else abs(x[i] - prev) / prev * 100
        b15 = (int(ends[i]) - q0 - 1) // 900
        out.append(Pivot(kind, int(ends[i]), int(ends[i]) + VIX_N * 300, size, (kind, b15) in p15))
        last[kind] = float(x[i])
    return out


def btc_turns(f: "Fives") -> tuple[np.ndarray, np.ndarray]:
    """BTC's 5-minute swing highs and lows (VIX_N bars each side), their close times."""
    hi = _swings(f.h.astype(np.float64), VIX_N, True)
    lo = _swings(f.low.astype(np.float64), VIX_N, False)
    return f.end[hi].astype(np.int64), f.end[lo].astype(np.int64)


def _any_in(ts: np.ndarray, a: int, b: int) -> bool:
    i = int(np.searchsorted(ts, a))
    return i < len(ts) and ts[i] < b


def _nearest_lag(ts: np.ndarray, at: int) -> float | None:
    i = int(np.searchsorted(ts, at - VIX_WINDOW))
    best = None
    while i < len(ts) and ts[i] <= at + VIX_WINDOW:
        d = int(ts[i]) - at
        if best is None or abs(d) < abs(best):
            best = d
        i += 1
    return None if best is None else best / 60


@dataclass
class TurnStat:
    n: int
    after_confirm: float | None
    after_pivot: float | None
    before: float | None
    median_lag_min: float | None
    base_after_confirm: float | None
    base_after_pivot: float | None
    base_before: float | None


def turn_shares(
    pivots: Sequence[Pivot], highs: np.ndarray, lows: np.ndarray
) -> tuple[float | None, float | None, float | None, float | None]:
    if not pivots:
        return None, None, None, None
    ac = ap = bf = 0
    lags = []
    for p in pivots:
        ts = lows if p.kind == "peak" else highs
        ac += _any_in(ts, p.confirmed, p.confirmed + VIX_WINDOW + 1)
        ap += _any_in(ts, p.at, p.at + VIX_WINDOW + 1)
        bf += _any_in(ts, p.at - VIX_WINDOW, p.at)
        lag = _nearest_lag(ts, p.at)
        if lag is not None:
            lags.append(lag)
    n = len(pivots)
    return ac / n, ap / n, bf / n, (float(np.median(lags)) if lags else None)


def turn_stat(
    pivots: Sequence[Pivot], highs: np.ndarray, lows: np.ndarray, grid: np.ndarray, seed: int
) -> TurnStat:
    ac, ap, bf, med = turn_shares(pivots, highs, lows)
    base: list[tuple[float, float, float]] = []
    rng = np.random.default_rng(seed)
    if pivots and len(grid):
        for _ in range(VIX_DRAWS):
            at = rng.choice(grid, size=len(pivots))
            fake = [
                Pivot(p.kind, int(t), int(t) + VIX_N * 300, None, None)
                for p, t in zip(pivots, at, strict=True)
            ]
            a, b, c, _ = turn_shares(fake, highs, lows)
            base.append((a or 0.0, b or 0.0, c or 0.0))
    mb = np.mean(base, axis=0) if base else (None, None, None)
    return TurnStat(len(pivots), ac, ap, bf, med, *(None if v is None else float(v) for v in mb))


def lead_lag(
    starts: Sequence[int],
    closes: Sequence[float | None],
    f: "Fives",
    vol_cut: float | None,
    seed: int = SEED,
) -> dict[str, Any]:
    """7a: corr(VIX return at a close, BTC return L bars later), overall, calm and volatile."""
    btc = {int(e): float(c) for e, c in zip(f.end, f.c, strict=True)}
    vix = {s + 300: c for s, c in zip(starts, closes, strict=True) if c is not None}

    def ret(m: Mapping[int, float], e: int) -> float | None:
        a, b = m.get(e - 300), m.get(e)
        return None if a is None or b is None or a <= 0 or b <= 0 else math.log(b / a)

    rb = {e: ret(btc, e) for e in btc}
    vol: dict[int, float] = {}
    for e in btc:
        xs = [rb.get(e - 300 * k) for k in range(12)]
        if all(x is not None for x in xs):
            vol[e] = float(np.std([x for x in xs if x is not None], ddof=1))
    pairs: dict[int, list[tuple[str, int, float, float]]] = {lag: [] for lag in VIX_LAGS}
    for e in sorted(vix):
        v = ret(vix, e)
        if v is None:
            continue
        for lag in VIX_LAGS:
            b = rb.get(e + 300 * lag)
            if b is not None:
                pairs[lag].append((datetime.fromtimestamp(e - 1, UTC).date().isoformat(), e, v, b))
    cut = (
        vol_cut if vol_cut is not None else (float(np.median(list(vol.values()))) if vol else None)
    )
    out: dict[str, Any] = {"vol_cut": cut}
    parts: list[tuple[str, Callable[[int], bool]]] = [
        ("all", lambda e: True),
        ("calm", lambda e: cut is not None and e in vol and vol[e] < cut),
        ("volatile", lambda e: cut is not None and e in vol and vol[e] >= cut),
    ]
    for name, keep in parts:
        sel = {lag: [p for p in ps_ if keep(p[1])] for lag, ps_ in pairs.items()}
        out[name] = _lag_peak(sel, seed)
    return out


def _corr(xs: Sequence[tuple[float, float]]) -> float | None:
    if len(xs) < 10:
        return None
    a = np.array(xs)
    if np.std(a[:, 0]) == 0 or np.std(a[:, 1]) == 0:
        return None
    return float(np.corrcoef(a[:, 0], a[:, 1])[0, 1])


def _lag_peak(sel: Mapping[int, list[tuple[str, int, float, float]]], seed: int) -> dict[str, Any]:
    corr = {lag: _corr([(v, b) for _, _, v, b in xs]) for lag, xs in sel.items()}
    have = {k: v for k, v in corr.items() if v is not None}
    if not have:
        return {"n": 0, "corr": corr, "peak_lag_min": None}
    peak = min(have, key=lambda k: have[k])
    days = sorted({d for xs in sel.values() for d, _, _, _ in xs})
    lags_b, peaks_b = [], []
    if len(days) >= 2:
        rng = np.random.default_rng(seed)
        by: dict[int, dict[str, list[tuple[float, float]]]] = {
            lag: defaultdict(list) for lag in sel
        }
        for lag, xs in sel.items():
            for d, _, v, b in xs:
                by[lag][d].append((v, b))
        for _ in range(BOOT // 2):
            pick = rng.choice(days, size=len(days))
            cs = {lag: _corr([p for d in pick for p in by[lag].get(d, [])]) for lag in sel}
            ok = {k: v for k, v in cs.items() if v is not None}
            if ok:
                k = min(ok, key=lambda k: ok[k])
                lags_b.append(k * 5)
                peaks_b.append(ok[k])
    return {
        "n": len(sel.get(0, [])),
        "days": len(days),
        "corr": {lag * 5: v for lag, v in corr.items()},
        "peak_lag_min": peak * 5,
        "peak_corr": have[peak],
        "peak_lag_ci": None
        if not lags_b
        else (float(np.percentile(lags_b, 2.5)), float(np.percentile(lags_b, 97.5))),
        "peak_corr_ci": None
        if not peaks_b
        else (float(np.percentile(peaks_b, 2.5)), float(np.percentile(peaks_b, 97.5))),
    }


def vix_at(pivots: Sequence[Pivot], now: int) -> Pivot | None:
    """The last pivot confirmed in the 15 minutes up to `now` (its size judged later)."""
    best = None
    for p in pivots:
        if now - VIX_WINDOW < p.confirmed <= now:
            best = p
    return best


# --------------------------------------------------------------------------- memories


def prior_rejections(rows: Sequence[DecisionRow]) -> dict[int, tuple[int, int]]:
    """Per row id: (buy, sell) rejection decisions earlier the same UTC day, their close within
    one range width of this row's close (rows are known at their close: causal)."""
    rej: dict[str, list[tuple[str, float, str]]] = defaultdict(list)
    for r in rows:
        if r.kind == di.DECISION and r.rule == "rejection" and r.direction:
            rej[r.day].append((r.time, r.close, r.direction))
    out: dict[int, tuple[int, int]] = {}
    for r in rows:
        if r.width is None:
            continue
        b = s = 0
        for t, c, d in rej.get(r.day, ()):
            if t < r.time and abs(c - r.close) <= r.width:
                b += d == BUY
                s += d == SELL
        out[id(r)] = (b, s)
    return out


@dataclass(frozen=True)
class Refill:
    """A journaled "DOM refill" sign (the shadow's defended level, #178): iceberg-like."""

    time: str
    price: float
    support: bool  # resting bids refilled (a buyer); False: asks (a seller)


def refills_of(shadow_days: Iterable[Mapping[str, Any]]) -> list[Refill]:
    out = []
    for day in shadow_days:
        for s in day.get("signals") or []:
            names = {g.get("name") for g in s.get("signs") or [] if isinstance(g, dict)}
            if "dom refill" in names and s.get("level") is not None:
                t = di._iso(s["time"]).isoformat()
                out.append(Refill(t, float(s["level"]), s.get("kind") == "support"))
    return out


def iceberg_marks(memory: Mapping[str, Any]) -> list[Refill]:
    """The level memory's "iceberg" marks (#348), with their side."""
    out = []
    for lv in memory.get("levels") or []:
        for e in lv.get("events") or []:
            if e.get("kind") == "iceberg":
                out.append(
                    Refill(
                        di._iso(e["time"]).isoformat(),
                        float(e["price"]),
                        e.get("side") == "support",
                    )
                )
    return out


# --------------------------------------------------------------------------- the features


@dataclass
class Features:
    """The new inputs of one row, all known at its close; None: not known (never a zero)."""

    h1_sma200_bp: float | None = None
    h1_slope_bp: float | None = None
    h1_ema_sma_bp: float | None = None
    h4_sma200_bp: float | None = None
    h4_slope_bp: float | None = None
    h4_ema_sma_bp: float | None = None
    c5_open: float | None = None
    c5_high: float | None = None
    c5_low: float | None = None
    c5_close: float | None = None
    c5_buy: float | None = None
    c5_sell: float | None = None
    sigma_open: float | None = None
    sigma_sd: float | None = None
    sigma_source: str | None = None
    sigma_k: int | None = None
    sigma_widths: float | None = None
    sigma_mid_bp: float | None = None
    prior_rej_buy: int | None = None
    prior_rej_sell: int | None = None
    refill_support: int | None = None  # None: no book recorded (the backtest)
    refill_resistance: int | None = None
    wy_phase: str | None = None
    wy_event: str | None = None
    wy_val: float | None = None
    wy_vah: float | None = None
    wy_poc: float | None = None
    wy_age: int | None = None
    wy_wall_in_va: bool | None = None
    dxy_ema_up: int | None = None
    dxy_source: str | None = None
    nq_stacked: int | None = None
    nq_source: str | None = None
    d200_5m_bp: float | None = None
    d200_30s_bp: float | None = None
    x_ema_sma_12: int | None = None
    gap_ema_sma_bp: float | None = None
    vol_ratio: float | None = None
    atr_ratio: float | None = None
    vix_kind: str | None = None  # the last VIX pivot confirmed in the 15 min before: peak, trough
    vix_size_pct: float | None = None
    vix_major: bool | None = None
    vix_source: str | None = None


FEATURES = tuple(f.name for f in fields(Features))


@dataclass
class Row:
    d: DecisionRow
    f: Features = field(default_factory=Features)


@dataclass
class Inputs:
    """What the features read, built once per source."""

    bars: Bars  # the decisions' 30 s bars
    htf: Bars  # the 30 s bars the 1 h and 4 h frames are built from
    sigma: dict[date, SigmaDay]
    refills: list[Refill] | None = None  # None: no book recorded
    dxy: Slots | None = None
    nq: Slots | None = None
    vix: tuple[list[int], list[float | None], str] | None = None


def featurize(rows: Sequence[DecisionRow], inp: Inputs) -> tuple[list[Row], dict[str, Any]]:
    """Every row with its features; and the side facts (the false breaks, the coverage)."""
    fives = Fives.of(inp.bars)
    frames = {
        tf: Frame.of(inp.htf, HOUR if tf == "1h" else FOUR, SLOPE_BARS[tf]) for tf in ("1h", "4h")
    }
    wy, breaks = wyckoff(inp.bars, fives)
    rej = prior_rejections(rows)
    by_day: dict[str, list[Refill]] = defaultdict(list)
    for x in inp.refills or []:
        by_day[x.time[:10]].append(x)
    out = []
    for r in rows:
        now = int(datetime.fromisoformat(r.time).timestamp())
        f = Features()
        for tf, fr in frames.items():
            a, s, g = fr.at(now, r.close)
            setattr(f, f"h{tf[0]}_sma200_bp", a)
            setattr(f, f"h{tf[0]}_slope_bp", s)
            setattr(f, f"h{tf[0]}_ema_sma_bp", g)
        k = fives.index(now)
        if k >= 0:
            f.c5_open, f.c5_high = float(fives.o[k]), float(fives.h[k])
            f.c5_low, f.c5_close = float(fives.low[k]), float(fives.c[k])
            f.c5_buy, f.c5_sell = _f(fives.buy[k]), _f(fives.sell[k])
            s2 = _f(fives.sma200[k])
            f.d200_5m_bp = None if s2 is None else abs(r.close - s2) / r.close * 1e4
            for name, v in fives.chop_parts(k).items():
                setattr(f, name, v)
        if r.sma200_30s is not None:
            f.d200_30s_bp = abs(r.close - r.sma200_30s) / r.close * 1e4
        sg = inp.sigma.get(date.fromisoformat(r.day))
        if sg is not None:
            f.sigma_open, f.sigma_sd, f.sigma_source = sg.open, sg.sd, sg.source
            f.sigma_k, f.sigma_widths, f.sigma_mid_bp = sigma_place(
                sg, r.range_low, r.range_high, r.close
            )
        if id(r) in rej:
            f.prior_rej_buy, f.prior_rej_sell = rej[id(r)]
        if inp.refills is not None and r.width is not None:
            near = [
                x
                for x in by_day.get(r.day, ())
                if x.time <= r.time and abs(x.price - r.close) <= r.width
            ]
            f.refill_support = sum(x.support for x in near)
            f.refill_resistance = sum(not x.support for x in near)
        w = wy.get(now)
        if w is not None:
            f.wy_phase, f.wy_event, f.wy_age = w.phase, w.event, w.age
            f.wy_val, f.wy_vah, f.wy_poc = w.val, w.vah, w.poc
            if w.val is not None and w.vah is not None and r.range_low is not None:
                f.wy_wall_in_va = (
                    r.range_low <= w.vah and r.range_high is not None and (r.range_high >= w.val)
                )
        if inp.dxy is not None:
            f.dxy_ema_up = inp.dxy.at(now)[1]
            f.dxy_source = inp.dxy.source if f.dxy_ema_up is not None else None
        if inp.nq is not None:
            f.nq_stacked = inp.nq.at(now)[0]
            f.nq_source = inp.nq.source if f.nq_stacked is not None else None
        out.append(Row(r, f))
    side: dict[str, Any] = {"breaks": breaks}
    if inp.vix is not None:
        side["vix"] = vix_side(out, inp.vix, fives)
    return out, side


def vix_side(
    rows: Sequence[Row], vix: tuple[list[int], list[float | None], str], fives: "Fives"
) -> dict[str, Any]:
    """B7: the pivots' cuts, each row's last confirmed pivot, 7a and 7b per sample."""
    starts, closes, source = vix
    piv = vix_pivots(starts, closes)
    live = bool(rows) and rows[0].d.source == "live"

    def oos(t: int) -> bool:
        return datetime.fromtimestamp(t - 1, UTC).date() >= ps.OOS_FROM

    sizes = [p.size_pct for p in piv if p.size_pct is not None and (live or not oos(p.at))]
    q1, q2 = (
        (float(np.percentile(sizes, 100 / 3)), float(np.percentile(sizes, 200 / 3)))
        if (len(sizes) >= 3)
        else (math.nan, math.nan)
    )

    def band(p: Pivot) -> str | None:
        if p.size_pct is None or not math.isfinite(q1):
            return None
        return "major" if p.size_pct >= q2 else "mid" if p.size_pct >= q1 else "secondary"

    for r in rows:
        now = int(datetime.fromisoformat(r.d.time).timestamp())
        p = vix_at(piv, now)
        if p is not None:
            r.f.vix_kind, r.f.vix_size_pct, r.f.vix_source = p.kind, p.size_pct, source
            b = band(p)
            r.f.vix_major = None if b is None else b == "major"
    highs, lows = btc_turns(fives)
    grid = np.array(
        [s + 300 for s, c in zip(starts, closes, strict=True) if c is not None], dtype=np.int64
    )
    samples: dict[str, Callable[[int], bool]] = (
        {"live": lambda t: True}
        if live
        else {"in sample": lambda t: not oos(t), "held out": lambda t: oos(t)}
    )
    turns: dict[str, dict[str, Any]] = {}
    lags: dict[str, Any] = {}
    cut = None
    for name, keep in samples.items():
        mine = [p for p in piv if keep(p.at)]
        g = grid[[keep(int(t)) for t in grid]] if len(grid) else grid
        tab: dict[str, Any] = {}
        for key, sel in (
            ("all", mine),
            *((b, [p for p in mine if band(p) == b]) for b in ("major", "mid", "secondary")),
            ("15 min swing too", [p for p in mine if p.is15]),
            ("5 min only", [p for p in mine if p.is15 is False]),
        ):
            tab[key] = asdict(turn_stat(sel, highs, lows, g, SEED + len(sel)))
        turns[name] = tab
        sel_s = [(s, c) for s, c in zip(starts, closes, strict=True) if keep(s + 300)]
        ll = lead_lag([s for s, _ in sel_s], [c for _, c in sel_s], fives, cut)
        cut = cut if cut is not None else ll.get("vol_cut")
        lags[name] = ll
    return {
        "source": source,
        "pivots": len(piv),
        "cuts_pct": [q1, q2],
        "cuts_from": "the live pivots" if live else "the in-sample pivots",
        "turns": turns,
        "lead_lag": lags,
    }


# --------------------------------------------------------------------------- the thresholds


@dataclass(frozen=True)
class Cuts:
    """The thresholds read on the in-sample decisions only (the module docstring)."""

    flat_1h: float
    flat_4h: float
    d200_5m: float
    d200_30s: float
    vol_ratio: float
    atr_ratio: float


def _q(xs: Iterable[float | None], q: float) -> float:
    v = [abs(x) for x in xs if x is not None and math.isfinite(x)]
    return float(np.percentile(v, q)) if v else math.nan


def cuts_of(rows: Sequence[Row]) -> Cuts:
    ins = [r for r in rows if r.d.kind == di.DECISION and not r.d.oos and r.d.source == "backtest"]
    return Cuts(
        _q((r.f.h1_slope_bp for r in ins), 100 / 3),
        _q((r.f.h4_slope_bp for r in ins), 100 / 3),
        _q((r.f.d200_5m_bp for r in ins), 100 / 3),
        _q((r.f.d200_30s_bp for r in ins), 100 / 3),
        _q((r.f.vol_ratio for r in ins), 100 / 3),
        _q((r.f.atr_ratio for r in ins), 100 / 3),
    )


def trend(r: Row, tf: str, kind: str, cuts: Cuts) -> str | None:
    p = "h1" if tf == "1h" else "h4"
    flat = cuts.flat_1h if tf == "1h" else cuts.flat_4h
    return trend_label(
        kind,
        getattr(r.f, f"{p}_sma200_bp"),
        getattr(r.f, f"{p}_slope_bp"),
        getattr(r.f, f"{p}_ema_sma_bp"),
        flat,
    )


def dir_of(t: str | None) -> str | None:
    return BUY if t == UP else SELL if t == DOWN else None


def defence(r: Row) -> str | None:
    side = r.d.wall_side or ("put" if r.d.kind == di.BLOCKED else None)
    return BUY if side == "put" else SELL if side == "call" else None


def candle_dir(r: Row) -> str | None:
    o, c = r.f.c5_open, r.f.c5_close
    if o is None or c is None or o == c:
        return None
    return BUY if c > o else SELL


def big(r: Row, hl: bool) -> bool | None:
    if r.f.c5_open is None or r.f.c5_close is None or r.f.c5_high is None or r.f.c5_low is None:
        return None
    if not r.d.width:
        return None
    size = (r.f.c5_high - r.f.c5_low) if hl else abs(r.f.c5_close - r.f.c5_open)
    return size > BIG * r.d.width


def aggression(r: Row) -> str | None:
    b, s = r.f.c5_buy, r.f.c5_sell
    if b is None or s is None:
        return None
    if b >= AGGRESSION * s and b > 0:
        return BUY
    if s >= AGGRESSION * b and s > 0:
        return SELL
    return None


def chop_score(r: Row, cuts: Cuts) -> int | None:
    parts: list[tuple[float | int | None, Callable[[float], bool]]] = [
        (r.f.d200_5m_bp, lambda x: x < cuts.d200_5m),
        (r.f.d200_30s_bp, lambda x: x < cuts.d200_30s),
        (r.f.x_ema_sma_12, lambda x: x >= 2),
        (r.f.vol_ratio, lambda x: x < cuts.vol_ratio),
        (r.f.atr_ratio, lambda x: x < cuts.atr_ratio),
    ]
    if any(v is None for v, _ in parts):
        return None
    return sum(bool(fn(float(v))) for v, fn in parts if v is not None)


def near_sigma(r: Row) -> bool | None:
    return None if r.f.sigma_widths is None else r.f.sigma_widths < 1.0


# --------------------------------------------------------------------------- the variants

Pick = Callable[[Row], str | None]
"""A variant's direction for a row (None: stand aside)."""


@dataclass(frozen=True)
class Variant:
    id: str
    insight: str
    universe: str  # "dec", "wall", "blocked", "range"
    text: str
    pick: Pick
    keep_drop: bool = False  # a pure filter on `dec` (keeps the rule's direction): combinable
    flip: bool = False


def _keep(cond: Callable[[Row], bool | None]) -> Pick:
    """Keep the rule's direction where `cond` is not False (a missing input keeps the row)."""

    def pick(r: Row) -> str | None:
        return None if cond(r) is False else r.d.direction

    return pick


def _trend_picks(tf: str, kind: str, cuts: Cuts) -> tuple[Pick, Pick, Pick, Pick]:
    """A's with-only, no-against, flip and alone picks for one trend definition."""

    def t_of(r: Row) -> str | None:
        return dir_of(trend(r, tf, kind, cuts))

    def with_only(r: Row) -> str | None:
        return r.d.direction if t_of(r) == r.d.direction else None

    def against(r: Row) -> bool | None:
        t = t_of(r)
        return None if t is None else t == r.d.direction

    def flip(r: Row) -> str | None:
        return t_of(r) or r.d.direction

    return with_only, _keep(against), flip, t_of


def _b1_picks(tf: str, cuts: Cuts) -> tuple[Pick, Pick]:
    def trend_else(r: Row) -> str | None:
        t = trend(r, tf, "strict", cuts)
        return dir_of(t) if t in (UP, DOWN) else defence(r) if t == "unclear" else None

    def unclear(r: Row) -> str | None:
        return defence(r) if trend(r, tf, "strict", cuts) == "unclear" else None

    return trend_else, unclear


def variants(cuts: Cuts) -> list[Variant]:
    vs: list[Variant] = []
    for tf in ("1h", "4h"):
        for kind in ("strict", "fast", "slow"):
            w, na, fl, alone = _trend_picks(tf, kind, cuts)
            vs += [
                Variant(
                    f"A-{tf}-{kind}-with-only",
                    "A",
                    "dec",
                    f"{tf} {kind} trend: only decisions with it",
                    w,
                    keep_drop=True,
                ),
                Variant(
                    f"A-{tf}-{kind}-no-against",
                    "A",
                    "dec",
                    f"{tf} {kind} trend: drop decisions against it",
                    na,
                    keep_drop=True,
                ),
                Variant(
                    f"A-{tf}-{kind}-flip",
                    "A",
                    "dec",
                    f"{tf} {kind} trend: against it, take the trend's side",
                    fl,
                    flip=True,
                ),
            ]
            if kind == "strict":
                vs.append(
                    Variant(
                        f"A-{tf}-strict-alone",
                        "A",
                        "range",
                        f"{tf} strict trend alone, every close in a range",
                        alone,
                    )
                )
    for tf in ("1h", "4h"):
        te, un = _b1_picks(tf, cuts)
        vs += [
            Variant(
                f"B1-{tf}-trend-else-defence",
                "B1",
                "wall",
                f"{tf} strict trend when clear, else the wall's defence",
                te,
            ),
            Variant(
                f"B1-{tf}-unclear-defence",
                "B1",
                "wall",
                f"only the {tf} unclear rows: the wall's defence",
                un,
            ),
        ]
    vs += [
        Variant(
            "B2-blocked-alone",
            "B2",
            "blocked",
            "the blocked buys (negative gamma) alone",
            lambda r: BUY,
        ),
        Variant(
            "B2-merged",
            "B2",
            "wall",
            "the decisions and the blocked buys together",
            lambda r: r.d.direction,
        ),
        Variant(
            "B2-blocked-1h-up",
            "B2",
            "blocked",
            "the blocked buys when the 1 h trend is up",
            lambda r: BUY if trend(r, "1h", "strict", cuts) == UP else None,
        ),
        Variant(
            "B3-near-sigma-defence",
            "B3",
            "wall",
            "near a sigma level (within 1 width): the wall's defence",
            lambda r: defence(r) if near_sigma(r) else None,
        ),
        Variant(
            "B3-near-sigma-keep-defence",
            "B3",
            "dec",
            "keep only the defence decisions near a sigma level",
            lambda r: r.d.direction if near_sigma(r) and defence(r) == r.d.direction else None,
            keep_drop=True,
        ),
        Variant(
            "B4-big-body",
            "B4",
            "range",
            "a big body (> 0.5 width): the candle's direction",
            lambda r: candle_dir(r) if big(r, False) else None,
        ),
        Variant(
            "B4-big-hl",
            "B4",
            "range",
            "a big high-low (> 0.5 width): the candle's direction",
            lambda r: candle_dir(r) if big(r, True) else None,
        ),
        Variant(
            "B4-small",
            "B4",
            "range",
            "a small candle (high-low <= 0.5 width): its direction",
            lambda r: candle_dir(r) if big(r, True) is False else None,
        ),
        Variant(
            "B4-big-body-prior-rejection",
            "B4",
            "range",
            "a big body with an earlier rejection the same way near it today",
            lambda r: (
                candle_dir(r)
                if big(r, False)
                and (
                    (candle_dir(r) == BUY and (r.f.prior_rej_buy or 0) > 0)
                    or (candle_dir(r) == SELL and (r.f.prior_rej_sell or 0) > 0)
                )
                else None
            ),
        ),
        Variant(
            "B4-big-body-refill",
            "B4",
            "range",
            "a big body with an earlier DOM refill on its side near it today (live only)",
            lambda r: (
                candle_dir(r)
                if big(r, False)
                and r.f.refill_support is not None
                and (
                    (candle_dir(r) == BUY and (r.f.refill_support or 0) > 0)
                    or (candle_dir(r) == SELL and (r.f.refill_resistance or 0) > 0)
                )
                else None
            ),
        ),
        Variant(
            "B4-dec-big-against-aside",
            "B4",
            "dec",
            "a big body against the decision: stand aside",
            _keep(
                lambda r: (
                    None
                    if not big(r, False) or candle_dir(r) is None
                    else candle_dir(r) == r.d.direction
                )
            ),
            keep_drop=True,
        ),
        Variant(
            "B4-dec-big-follow",
            "B4",
            "dec",
            "a big body against the decision: follow it",
            lambda r: candle_dir(r) if big(r, False) and candle_dir(r) else r.d.direction,
            flip=True,
        ),
        Variant(
            "B5-aside-in-A",
            "B5",
            "dec",
            "stand aside in Wyckoff phase A",
            _keep(lambda r: None if r.f.wy_phase is None else r.f.wy_phase != "A"),
            keep_drop=True,
        ),
        Variant(
            "B5-C-events",
            "B5",
            "range",
            "a spring: buy; an upthrust: sell",
            lambda r: (
                BUY if r.f.wy_event == "spring" else SELL if r.f.wy_event == "upthrust" else None
            ),
        ),
        Variant(
            "B6.1-dxy-alone",
            "B6.1",
            "range",
            "DXY 15 min EMA 9 vs SMA 20, BTC the other way",
            lambda r: None if r.f.dxy_ema_up is None else SELL if r.f.dxy_ema_up else BUY,
        ),
        Variant(
            "B6.1-dec-drop-against",
            "B6.1",
            "dec",
            "drop the decisions against the DXY",
            _keep(
                lambda r: (
                    None
                    if r.f.dxy_ema_up is None
                    else (SELL if r.f.dxy_ema_up else BUY) == r.d.direction
                )
            ),
            keep_drop=True,
        ),
        Variant(
            "B6.1-dec-flip",
            "B6.1",
            "dec",
            "against the DXY, take the DXY's side",
            lambda r: r.d.direction if r.f.dxy_ema_up is None else SELL if r.f.dxy_ema_up else BUY,
            flip=True,
        ),
        Variant(
            "B6.2-nq-alone",
            "B6.2",
            "range",
            "Nasdaq 5 min stacked trend alone",
            lambda r: BUY if r.f.nq_stacked == 2 else SELL if r.f.nq_stacked == 0 else None,
        ),
        Variant(
            "B6.2-nq-aggression",
            "B6.2",
            "range",
            "Nasdaq stacked trend with BTC's aggression the same way",
            lambda r: (lambda d: d if d is not None and aggression(r) == d else None)(
                BUY if r.f.nq_stacked == 2 else SELL if r.f.nq_stacked == 0 else None
            ),
        ),
        Variant(
            "B6.2-dec-drop-against",
            "B6.2",
            "dec",
            "drop the decisions against the Nasdaq trend with aggression",
            _keep(
                lambda r: (
                    lambda d: None if d is None or aggression(r) != d else d == r.d.direction
                )(BUY if r.f.nq_stacked == 2 else SELL if r.f.nq_stacked == 0 else None)
            ),
            keep_drop=True,
        ),
        Variant(
            "B6.3-skip-wait",
            "B6.3",
            "dec",
            "skip the decisions when the chop score says wait",
            _keep(lambda r: (lambda s: None if s is None else s < CHOP_WAIT)(chop_score(r, cuts))),
            keep_drop=True,
        ),
        Variant(
            "B7-vix-alone",
            "B7",
            "range",
            "a major VIX pivot confirmed in the last 15 min: a peak buys, a trough sells",
            vix_dir,
        ),
        Variant(
            "B7-dec-drop-against",
            "B7",
            "dec",
            "drop the decisions against a major VIX pivot",
            _keep(lambda r: None if vix_dir(r) is None else vix_dir(r) == r.d.direction),
            keep_drop=True,
        ),
        Variant(
            "B7-dec-flip",
            "B7",
            "dec",
            "against a major VIX pivot, take the VIX's side",
            lambda r: vix_dir(r) or r.d.direction,
            flip=True,
        ),
    ]
    return vs


def vix_dir(r: Row) -> str | None:
    if not r.f.vix_major:
        return None
    return BUY if r.f.vix_kind == "peak" else SELL if r.f.vix_kind == "trough" else None


def combinations(vs: Sequence[Variant], ins: Mapping[str, "Stat"]) -> list[Variant]:
    """The pre-registered combinations (module docstring), chosen on the in-sample stats."""
    filters = [
        v for v in vs if v.keep_drop and ins[v.id].resolved >= MIN_N and ins[v.id].diff is not None
    ]
    chosen = [v for v in filters if (ins[v.id].diff_ci or (0.0, 0.0))[0] > 0]
    how = "the in-sample by-day interval of the difference above 0"
    if not chosen:
        chosen = sorted(filters, key=lambda v: -(ins[v.id].diff or 0.0))[:3]
        how = "none cleared the interval: the three best in-sample differences"
    picks = [v.pick for v in chosen]
    names = ", ".join(v.id for v in chosen)

    def all_keep(r: Row) -> str | None:
        return r.d.direction if all(p(r) is not None for p in picks) else None

    out = [Variant("COMBO-filters", "combo", "dec", f"AND of {names} ({how})", all_keep)]
    flips = [v for v in vs if v.flip and ins[v.id].resolved >= MIN_N and ins[v.id].diff is not None]
    if flips:
        best = max(flips, key=lambda v: ins[v.id].diff or -1.0)

        def with_flip(r: Row, best: Variant = best) -> str | None:
            return best.pick(r) if all_keep(r) is not None else None

        out.append(
            Variant(
                "COMBO-filters+flip",
                "combo",
                "dec",
                f"the same, the direction from {best.id}",
                with_flip,
            )
        )
    return out


# --------------------------------------------------------------------------- statistics


def universe(rows: Sequence[Row], name: str) -> list[Row]:
    if name == "dec":
        return [r for r in rows if r.d.kind == di.DECISION]
    if name == "blocked":
        return [r for r in rows if r.d.kind == di.BLOCKED]
    if name == "wall":
        return [r for r in rows if r.d.kind in (di.DECISION, di.BLOCKED)]
    if rows and rows[0].d.source == "live":
        return list(rows)
    order = {di.DECISION: 0, di.BLOCKED: 1, di.NONE: 2}
    best: dict[str, Row] = {}
    for r in rows:
        if r.d.where != "in a range":
            continue
        o = best.get(r.d.time)
        if o is None or order[r.d.kind] < order[o.d.kind]:
            best[r.d.time] = r
    return [best[t] for t in sorted(best)]


def outcome(r: Row, direction: str) -> tuple[str | None, float | None]:
    """(the hit in `direction` from the raw barrier, the playbook's net bp of that side)."""
    hit = di.hit_of(r.d.first_60, direction)
    pb = None
    if r.d.direction == direction:
        pb = r.d.pb_bp
    elif r.d.direction is not None:
        pb = r.d.pb_opp_bp
    return hit, pb


@dataclass
class Stat:
    name: str
    universe_n: int
    kept: int
    right: int
    wrong: int
    neither: int
    p: float | None
    ci: tuple[float, float] | None
    day_ci: tuple[float, float] | None
    coin_p: float | None
    pb_n: int
    pb_bp: float | None
    pb_ci: tuple[float, float] | None
    plain_p: float | None
    diff: float | None
    diff_ci: tuple[float, float] | None

    @property
    def resolved(self) -> int:
        return self.right + self.wrong

    @property
    def share(self) -> float | None:
        return self.kept / self.universe_n if self.universe_n else None

    @property
    def neither_share(self) -> float | None:
        n = self.right + self.wrong + self.neither
        return self.neither / n if n else None


def _day_counts(pairs: Iterable[tuple[str, str | None]]) -> dict[str, list[int]]:
    by: dict[str, list[int]] = {}
    for day, h in pairs:
        if h in (di.RIGHT, di.WRONG):
            by.setdefault(day, [0, 0])[0 if h == di.RIGHT else 1] += 1
    return by


def _boot_p(by: Mapping[str, list[int]], days: Sequence[str], idx: np.ndarray) -> np.ndarray:
    arr = np.array([by.get(d, [0, 0]) for d in days], dtype=np.float64)
    r = arr[idx, 0].sum(axis=1)
    t = r + arr[idx, 1].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        p: np.ndarray = np.where(t > 0, r / np.maximum(t, 1), np.nan)
    return p


def evaluate(
    name: str, uni: Sequence[Row], pick: Pick, plain: Sequence[Row], seed: int = SEED
) -> Stat:
    """`pick` on its universe against the plain rule on `plain` (the same sample's decisions)."""
    kept: list[tuple[Row, str, str | None, float | None]] = []
    for r in uni:
        d = pick(r)
        if d is not None:
            h, pb = outcome(r, d)
            kept.append((r, d, h, pb))
    c = Counter(h for _, _, h, _ in kept if h is not None)
    right, wrong = c[di.RIGHT], c[di.WRONG]
    neither = c[di.NEITHER] + c[di.BOTH]
    res = right + wrong
    rng = np.random.default_rng(seed + len(kept))
    coins = [
        (h == di.RIGHT) != bool(f)
        for (_, _, h, _), f in zip(kept, rng.random(len(kept)) < 0.5, strict=True)
        if h in (di.RIGHT, di.WRONG)
    ]
    pbs = [pb for _, _, _, pb in kept if pb is not None]
    pl = Counter(r.d.hit_60 for r in plain)
    plain_res = pl[di.RIGHT] + pl[di.WRONG]
    plain_p = pl[di.RIGHT] / plain_res if plain_res else None
    p = right / res if res else None
    v_by = _day_counts((r.d.day, h) for r, _, h, _ in kept)
    p_by = _day_counts((r.d.day, r.d.hit_60) for r in plain)
    days = sorted(set(v_by) | set(p_by))
    day_ci = diff_ci = None
    if len(days) >= 2:
        idx = np.random.default_rng(seed).integers(0, len(days), size=(BOOT, len(days)))
        pv = _boot_p(v_by, days, idx)
        if res:
            ok = pv[np.isfinite(pv)]
            day_ci = (float(np.percentile(ok, 2.5)), float(np.percentile(ok, 97.5)))
        if res and plain_res:
            dd = pv - _boot_p(p_by, days, idx)
            dd = dd[np.isfinite(dd)]
            if len(dd):
                diff_ci = (float(np.percentile(dd, 2.5)), float(np.percentile(dd, 97.5)))
    return Stat(
        name=name,
        universe_n=len(uni),
        kept=len(kept),
        right=right,
        wrong=wrong,
        neither=neither,
        p=p,
        ci=wilson(right, res),
        day_ci=day_ci,
        coin_p=sum(coins) / len(coins) if coins else None,
        pb_n=len(pbs),
        pb_bp=float(np.mean(pbs)) if pbs else None,
        pb_ci=di._mean_ci(pbs),
        plain_p=plain_p,
        diff=None if p is None or plain_p is None else p - plain_p,
        diff_ci=diff_ci,
    )


SAMPLES = ("in sample", "held out", "live")


def split(rows: Sequence[Row]) -> dict[str, list[Row]]:
    return {
        "in sample": [r for r in rows if r.d.source == "backtest" and not r.d.oos],
        "held out": [r for r in rows if r.d.source == "backtest" and r.d.oos],
        "live": [r for r in rows if r.d.source == "live"],
    }


def judge(ins: Stat, oos: Stat) -> str:
    """Candidate: the held-out by-day interval of the difference above 0, the in-sample
    difference above 0, n >= 30 held out. Watch: better in one half. Else no."""
    if (
        oos.resolved >= MIN_N
        and oos.diff_ci is not None
        and oos.diff_ci[0] > 0
        and ins.diff is not None
        and ins.diff > 0
    ):
        return "candidate"
    if (ins.diff or -1) > 0 or (oos.diff or -1) > 0:
        return "watch"
    return "no"


@dataclass
class Result:
    variant: Variant
    stats: dict[str, Stat]
    verdict: str


def run_variants(rows: Sequence[Row], vs: Sequence[Variant]) -> list[Result]:
    parts = split(rows)
    plain = {s: universe(parts[s], "dec") for s in SAMPLES}
    out = []
    for v in vs:
        st = {s: evaluate(v.id, universe(parts[s], v.universe), v.pick, plain[s]) for s in SAMPLES}
        out.append(Result(v, st, judge(st["in sample"], st["held out"])))
    return out


Bucketer = Callable[[Row], str | None]


def buckets(
    rows: Sequence[Row], uni: str, by: Bucketer, pick: Pick, label: str
) -> list[tuple[str, dict[str, Stat]]]:
    """A descriptive split: `pick`'s hit per value of `by`, each sample apart."""
    parts = split(rows)
    out: dict[str, dict[str, Stat]] = {}
    keys: set[str] = set()
    for s in SAMPLES:
        for r in universe(parts[s], uni):
            k = by(r)
            if k is not None:
                keys.add(k)
    for k in sorted(keys):
        out[k] = {}
        for s in SAMPLES:
            u = [r for r in universe(parts[s], uni) if by(r) == k]
            out[k][s] = evaluate(f"{label}: {k}", u, pick, universe(parts[s], "dec"))
    return list(out.items())


def _widths_band(x: float | None) -> str | None:
    if x is None:
        return None
    return "< 0.5 w" if x < 0.5 else "0.5-1 w" if x < 1 else "1-2 w" if x < 2 else ">= 2 w"


def _bp_band(x: float | None) -> str | None:
    if x is None:
        return None
    return "< 10 bp" if x < 10 else "10-25 bp" if x < 25 else "25-50 bp" if x < 50 else ">= 50 bp"


def false_breaks(breaks: Sequence[tuple[str, bool]]) -> dict[str, tuple[int, int]]:
    out: dict[str, list[int]] = {"A": [0, 0], "B": [0, 0]}
    for ph, false in breaks:
        out[ph][0] += int(false)
        out[ph][1] += 1
    return {k: (v[0], v[1]) for k, v in out.items()}


# --------------------------------------------------------------------------- the report


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f} %"


def _ci(ci: tuple[float, float] | None) -> str:
    return "-" if ci is None else f"{ci[0] * 100:.0f}-{ci[1] * 100:.0f} %"


def _pp(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:+.1f} pp"


def _ppci(ci: tuple[float, float] | None) -> str:
    return "-" if ci is None else f"{ci[0] * 100:+.1f}, {ci[1] * 100:+.1f}"


def _bp(x: float | None) -> str:
    return "-" if x is None else f"{x:+.1f}"


def cell(s: Stat) -> str:
    thin = " thin" if s.resolved < MIN_N else ""
    return f"{_pct(s.p)} ({_ci(s.day_ci)}) n {s.resolved}{thin}"


V_HEAD = [
    "| variant | universe | in sample: hit (by day), n | held out: hit (by day), n | kept in/out "
    "| Δ vs plain, held out (by day 95 %) | Δ in | coin out | playbook bp in / out | live: hit, n "
    "| verdict |",
    "|---|---|---|---|---|---|---|---|---|---|---|",
]


def result_row(x: Result) -> str:
    i, o, lv = x.stats["in sample"], x.stats["held out"], x.stats["live"]
    live = "-" if lv.universe_n == 0 else cell(lv)
    return (
        f"| **{x.variant.id}**: {x.variant.text} | {x.variant.universe} | {cell(i)} | {cell(o)} | "
        f"{_pct(i.share)} / {_pct(o.share)} | {_pp(o.diff)} ({_ppci(o.diff_ci)}) | "
        f"{_pp(i.diff)} | {_pct(o.coin_p)} | {_bp(i.pb_bp)} / {_bp(o.pb_bp)} | {live} | "
        f"**{x.verdict}** |"
    )


B_HEAD = [
    "| bucket | in sample: hit (Wilson; by day), n | held out: hit (Wilson; by day), n | "
    "neither in / out | playbook bp in / out | live: hit, n |",
    "|---|---|---|---|---|---|",
]


def bucket_row(name: str, st: Mapping[str, Stat]) -> str:
    i, o, lv = st["in sample"], st["held out"], st["live"]

    def c(s: Stat) -> str:
        thin = " **thin**" if s.resolved < MIN_N else ""
        return f"{_pct(s.p)} ({_ci(s.ci)}; {_ci(s.day_ci)}), n {s.resolved}{thin}"

    live = "-" if lv.universe_n == 0 else f"{_pct(lv.p)}, n {lv.resolved}"
    return (
        f"| {name} | {c(i)} | {c(o)} | {_pct(i.neither_share)} / {_pct(o.neither_share)} | "
        f"{_bp(i.pb_bp)} / {_bp(o.pb_bp)} | {live} |"
    )


def coverage(rows: Sequence[Row], attr: str) -> str:
    parts = split(rows)
    out = []
    for s in SAMPLES:
        dec = universe(parts[s], "dec")
        if not dec:
            continue
        have = sum(getattr(r.f, attr) is not None for r in dec)
        out.append(f"{s} {have}/{len(dec)}")
    return ", ".join(out)


def vix_lines(vix: Mapping[str, Any]) -> list[str]:
    """B7's 7a and 7b tables, per source and sample."""
    out = ["### B7. The VIX: lead-lag (7a)", ""]
    if not vix:
        return [*out, "No intraday VIX: the TradingView history is pending.", ""]
    out += [
        "Correlation of the VIX's 5-minute return with BTC's L minutes later (L > 0: the VIX "
        "leads). The peak is the most negative; its interval a by-day bootstrap.",
        "",
        "| source, sample | closes | n | days | peak lag (95 %) | corr at peak (95 %) | "
        "corr at -10 / -5 / 0 / +5 / +10 / +15 min |",
        "|---|---|---:|---:|---|---|---|",
    ]
    for src, v in vix.items():
        for sample, ll in v["lead_lag"].items():
            for part in ("all", "calm", "volatile"):
                x = ll.get(part) or {}
                c = x.get("corr") or {}
                ci = x.get("peak_lag_ci")
                cc = x.get("peak_corr_ci")
                pk = x.get("peak_corr")
                vals = " / ".join(
                    "-" if c.get(k, c.get(str(k))) is None else f"{c.get(k, c.get(str(k))):+.2f}"
                    for k in (-10, -5, 0, 5, 10, 15)
                )
                out.append(
                    f"| {src} ({v['source']}), {sample} | {part} | {x.get('n', 0)} | "
                    f"{x.get('days', 0)} | {x.get('peak_lag_min')} min "
                    f"({'-' if not ci else f'{ci[0]:.0f}, {ci[1]:.0f}'}) | "
                    f"{'-' if pk is None else f'{pk:+.2f}'} "
                    f"({'-' if not cc else f'{cc[0]:+.2f}, {cc[1]:+.2f}'}) | {vals} |"
                )
    out += [
        "",
        "### B7. The VIX's turns and BTC's (7b)",
        "",
        "A VIX peak is matched with a BTC 5-minute swing low, a trough with a swing high. "
        "After confirmation: the BTC turn within 15 min after the VIX pivot is confirmed "
        "(tradable). After the pivot: within 15 min after the pivot bar (descriptive). Before: "
        "BTC turned in the 15 min before the VIX's pivot bar (the VIX late). Base: the same "
        "shares at random in-hours times. Lag: the nearest opposite BTC turn within ±15 min, "
        "BTC - VIX in minutes (> 0: the VIX led).",
        "",
        "| source, sample | bucket | pivots | after confirmation (base) | after the pivot (base) | "
        "before: VIX late (base) | median lag min |",
        "|---|---|---:|---|---|---|---:|",
    ]
    for src, v in vix.items():
        for sample, tab in v["turns"].items():
            for key, t in tab.items():
                thin = " **thin**" if (t["n"] or 0) < MIN_N else ""
                med = t["median_lag_min"]
                out.append(
                    f"| {src}, {sample} | {key} | {t['n']}{thin} | {_pct(t['after_confirm'])} "
                    f"({_pct(t['base_after_confirm'])}) | {_pct(t['after_pivot'])} "
                    f"({_pct(t['base_after_pivot'])}) | {_pct(t['before'])} "
                    f"({_pct(t['base_before'])}) | {'-' if med is None else f'{med:+.1f}'} |"
                )
        q = v["cuts_pct"]
        out.append("")
        out.append(
            f"{src}: {v['pivots']} pivots; major >= {q[1]:.2f} %, mid >= {q[0]:.2f} % "
            f"(the terciles of {v['cuts_from']})."
        )
    return out


def render(
    rows: Sequence[Row],
    results: Sequence[Result],
    combos: Sequence[Result],
    tables: Mapping[str, list[tuple[str, dict[str, Stat]]]],
    breaks: Mapping[str, Mapping[str, tuple[int, int]]],
    cuts: Cuts,
    looked: int,
    notes: Mapping[str, str],
    vix: Mapping[str, Any],
    first: date,
    last: date,
) -> str:
    by = {x.variant.id: x for x in [*results, *combos]}
    parts = split(rows)
    plain = {
        s: evaluate(
            "plain", universe(parts[s], "dec"), lambda r: r.d.direction, universe(parts[s], "dec")
        )
        for s in SAMPLES
    }
    lines = [
        f"## Study 3: what tells the direction? ({first} → {last}, and live)",
        "",
        "### The plain rule (study 1's decisions, their own direction)",
        "",
        "| sample | hit (Wilson; by day) | n resolved | neither | playbook bp/slice |",
        "|---|---|---:|---:|---:|",
        *(
            f"| {s} | {_pct(p.p)} ({_ci(p.ci)}; {_ci(p.day_ci)}) | {p.resolved} | {p.neither} | "
            f"{_bp(p.pb_bp)} |"
            for s, p in plain.items()
            if p.universe_n
        ),
        "",
        f"**{looked} comparisons** were made (each variant and bucket in sample and held out). At "
        f"95 % about {looked // 20} would look significant by chance alone.",
        "",
        "Thresholds read on the in-sample decisions only: flat 1 h slope < "
        f"{cuts.flat_1h:.1f} bp / 10 h, flat 4 h slope < {cuts.flat_4h:.1f} bp / 24 h; chop: "
        f"|close - 5 min SMA 200| < {cuts.d200_5m:.1f} bp, |close - 30 s SMA 200| < "
        f"{cuts.d200_30s:.1f} bp, volume ratio < {cuts.vol_ratio:.2f}, ATR ratio < "
        f"{cuts.atr_ratio:.2f}.",
        "",
        "### Every variant",
        "",
        "Δ is the variant's hit rate minus the plain rule's on the same sample (percentage "
        "points), the interval a by-day paired bootstrap. Kept: the share of its universe the "
        "variant trades. Coin: a seeded coin on the same kept rows.",
        "",
        *V_HEAD,
        *(result_row(x) for x in results),
        "",
        "### The combinations (chosen on the in-sample days)",
        "",
        *V_HEAD,
        *(result_row(x) for x in combos),
        "",
    ]
    for title, key, intro in (
        (
            "A. The 1 h strict trend: the decisions by trend",
            "A-trend-1h",
            "With or against the 1 h strict trend, the decisions' own direction.",
        ),
        ("A. The 4 h strict trend", "A-trend-4h", "The same on 4 h."),
        (
            "B1. The wall's defence when the 1 h trend is unclear",
            "B1-unclear",
            "The defence direction's hit, decisions and blocked buys, by the 1 h strict label.",
        ),
        (
            "B3. The defence direction near the sigma levels (range widths)",
            "B3-widths",
            "The distance from the wall range to the nearest ±1 / ±2 sigma level, in range widths.",
        ),
        ("B3. ... in bp (the range's middle to the level)", "B3-bp", "The same, in bp."),
        (
            "B4. Candle direction by size (every close in a range)",
            "B4-size",
            "The decision candle's colour as the direction.",
        ),
        ("B5. The decisions by Wyckoff phase", "B5-dec", "The decisions' own direction."),
        ("B5. The defence direction by Wyckoff phase", "B5-def", "Decisions and blocked buys."),
        (
            "B5. The phases with the wall range inside the value area",
            "B5-va",
            "Decisions whose "
            "wall range overlaps the day's value area (the VPVR confirms the range).",
        ),
        ("B6.3. The decisions by chop score", "B63-score", "0 = no quiet flag, 5 = all five."),
        ("B6.3. Wait (score ≥ 3) vs the rest", "B63-wait", "The share of neither is the point."),
    ):
        lines += [
            f"### {title}",
            "",
            intro,
            "",
            *B_HEAD,
            *(bucket_row(k, st) for k, st in tables.get(key, [])),
            "",
        ]
    lines += [
        "### B5. False breakouts in phase A and B",
        "",
        "A candle in phase A or B that trades beyond the day's value area; false when the close "
        "3 candles later is not beyond the broken edge.",
        "",
        "| sample | phase A: false / breaks | phase B: false / breaks |",
        "|---|---|---|",
    ]
    for s, fb in breaks.items():
        a, b = fb.get("A", (0, 0)), fb.get("B", (0, 0))

        def fr(x: tuple[int, int]) -> str:
            return (
                f"{_pct(x[0] / x[1] if x[1] else None)} ({_ci(wilson(x[0], x[1]))}), "
                f"{x[0]} / {x[1]}"
            )

        lines.append(f"| {s} | {fr(a)} | {fr(b)} |")
    lines += ["", *vix_lines(vix)]
    lines += [
        "",
        "### Coverage (decisions with the input)",
        "",
        *(f"- {k}: {v}" for k, v in notes.items()),
        "",
        "### The rows (for the entry study)",
        "",
        f"Parquet, schema {ROWS_SCHEMA}, in the study's cache (`rows-<source>....parquet`): "
        "study 1's columns, then: " + ", ".join(f"`{c}`" for c in FEATURES) + ".",
    ]
    _ = by
    return "\n".join(lines)


# --------------------------------------------------------------------------- inputs


def concat(a: Bars, b: Bars) -> Bars:
    """`a`, then the bars of `b` after `a`'s last."""
    if len(a) == 0:
        return b
    k = int(np.searchsorted(b.t, int(a.t[-1]), side="right"))
    t = b.slice(k, len(b))
    return Bars(
        a.interval,
        np.r_[a.t, t.t],
        np.r_[a.o, t.o],
        np.r_[a.h, t.h],
        np.r_[a.low, t.low],
        np.r_[a.c, t.c],
        np.r_[a.v, t.v],
        np.r_[a.buy, t.buy],
        np.r_[a.sell, t.sell],
    )


def sigma_backtest(
    store: ResearchStore, bars: Bars, first: date, last: date
) -> dict[date, SigmaDay]:
    import pyarrow.parquet as pq

    out: dict[date, SigmaDay] = {}
    for d in (first + timedelta(days=i) for i in range((last - first).days + 1)):
        p = store.root / "options_chain" / "asset=BTC" / f"date={d}" / "part.parquet"
        op = day_open(bars, d)
        if not p.exists() or op is None:
            continue
        cols = ["time", "expiry", "strike", "iv", "underlying_price"]
        rows = pq.read_table(p, columns=cols).to_pylist()
        iv = chain_sigma_iv(rows, ps._midnight(d))
        s = day_sigma(op, iv)
        if s is not None:
            out[d] = SigmaDay(op, s.sd, "atm-iv")
    return out


def sigma_dvol(
    dvol_t: np.ndarray, dvol: np.ndarray, bars: Bars, days: Iterable[date]
) -> dict[date, SigmaDay]:
    from agentic_daytrade_lab.research.playbook_replay import dvol_at_midnight

    out: dict[date, SigmaDay] = {}
    for d in days:
        op = day_open(bars, d)
        dv = dvol_at_midnight(dvol_t, dvol, int(ps._midnight(d).timestamp()) // 86400)
        if op is not None and dv is not None:
            s = day_sigma(op, dv / 100)
            if s is not None:
                out[d] = SigmaDay(op, s.sd, "dvol")
    return out


def tv_slots(root: Path) -> tuple[Slots | None, Slots | None]:
    folder = root / TV_DIR
    out: list[Slots | None] = []
    for name, slot in ((TV_DXY, 900), (TV_NQ, 300)):
        p = folder / name
        out.append(
            decode_tv(json.loads(p.read_text()), slot, "tradingview") if p.exists() else None
        )
    return out[0], out[1]


def live_slots(
    cache: Path, first: date, last: date, url: str, say: Callable[[str], None]
) -> tuple[Slots | None, Slots | None]:
    eur = fetch_xmarkets(cache, "EURUSDUSDC", first, last, url, say)
    qqq = fetch_xmarkets(cache, "QQQUSDT", first, last, url, say)
    dxy = nq = None
    if eur:
        s, c = bucket_closes(eur, 900, True, "fx_hours")
        dxy = slots_of_closes(s, c, 900, "live: EURUSD index inverted (Binance, recorder)")
    if qqq:
        s, c = bucket_closes(qqq, 300, False, "us_cash")
        nq = slots_of_closes(s, c, 300, "live: QQQ index (Binance, recorder), US cash session")
    return dxy, nq


def fetch_shadow(
    cache: Path, first: date, last: date, url: str, say: Callable[[str], None]
) -> list[dict[str, Any]] | None:
    import httpx

    folder = cache / "shadow"
    folder.mkdir(parents=True, exist_ok=True)
    fresh = date.today() - timedelta(days=1)
    out = []
    day = first
    try:
        while day <= last:
            p = folder / f"shadow-{day}.json"
            if not p.exists() or day >= fresh:
                body = httpx.get(
                    f"{url}/api/shadow", params={"date": day.isoformat()}, timeout=30
                ).json()
                write_text(p, json.dumps(body))
                time.sleep(0.3)
            out.append(json.loads(p.read_text()))
            day += timedelta(days=1)
    except (httpx.HTTPError, ValueError) as e:
        say(f"the monitor's /api/shadow is not reachable ({e}): no DOM refills")
        return None
    return out


def fetch_memory(cache: Path, url: str, say: Callable[[str], None]) -> dict[str, Any] | None:
    import httpx

    p = cache / "level-memory.json"
    try:
        body = httpx.get(f"{url}/api/level-memory", timeout=30).json()
        write_text(p, json.dumps(body))
    except (httpx.HTTPError, ValueError) as e:
        say(f"the monitor's /api/level-memory is not reachable ({e})")
        if not p.exists():
            return None
    return dict(json.loads(p.read_text()))


# --------------------------------------------------------------------------- rows on disk


def save(rows: Sequence[Row], path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    path.parent.mkdir(parents=True, exist_ok=True)
    data = [
        {
            **asdict(r.d),
            **{f"f_{k}": v for k, v in asdict(r.f).items()},
            "filters_schema": ROWS_SCHEMA,
        }
        for r in rows
    ]
    tmp = path.with_suffix(".tmp")
    pq.write_table(pa.Table.from_pylist(data), tmp)
    tmp.replace(path)


def load(path: Path) -> list[Row]:
    import pyarrow.parquet as pq

    out = []
    dn = {f.name for f in fields(DecisionRow)}
    for x in pq.read_table(path).to_pylist():
        if x.get("filters_schema") != ROWS_SCHEMA:
            raise ValueError(f"{path}: rows schema {x.get('filters_schema')}: run again")
        d = DecisionRow(**{k: v for k, v in x.items() if k in dn})
        f = Features(**{k: x.get(f"f_{k}") for k in FEATURES})
        out.append(Row(d, f))
    return out


# --------------------------------------------------------------------------- the study


def backtest_rows(
    store: ResearchStore,
    direction_cache: Path,
    cache: Path,
    first: date,
    last: date,
    say: Callable[[str], None],
) -> tuple[list[Row], dict[str, Any]]:
    from agentic_daytrade_lab.research.playbook_replay import build_series
    from agentic_daytrade_lab.research.stable_walls_study import check_load

    path = di.rows_path(direction_cache, "backtest", first, last)
    if not path.exists():
        raise ValueError(f"{path}: run `adl-research direction` first (study 1's rows)")
    base = di.load_rows(path)
    check_load(LOAD)
    t0 = time.monotonic()
    a = ps._midnight(first) - timedelta(days=ps.WARM_DAYS)
    b = ps._midnight(last) + timedelta(days=1)
    spot = store.load(BINANCE_SPOT, THIRTY, a, b)
    perp = store.load(DERIBIT_PERP, THIRTY, a, b)
    days = [a.date() + timedelta(days=i) for i in range((b - a).days)]
    series, used = build_series(spot, perp, days)
    htf = store.load(BINANCE_SPOT, THIRTY, ps._midnight(first) - timedelta(days=HTF_WARM_DAYS), b)
    sig = sigma_backtest(store, series.bars, first, last)
    dxy, nq = tv_slots(store.root)
    vp = store.root / TV_DIR / TV_VIX
    vix = (*decode_vix(json.loads(vp.read_text())), "tradingview TVC:VIX") if vp.exists() else None
    say(
        f"loaded in {time.monotonic() - t0:.0f} s ({sum(s == BINANCE_SPOT for s in used.values())}"
        f" spot days); {len(sig)} sigma days; TradingView: {'yes' if dxy or nq else 'not yet'}"
    )
    rows, side = featurize(base, Inputs(series.bars, htf, sig, None, dxy, nq, vix))
    side["spot_days"] = sorted(str(d) for d, s in used.items() if s == BINANCE_SPOT)
    return rows, side


def extend_dvol(
    dvol_t: np.ndarray, dvol: np.ndarray, say: Callable[[str], None]
) -> tuple[np.ndarray, np.ndarray]:
    """The store's hourly DVOL and the hours after its last one, from Deribit's public API."""
    import httpx

    from agentic_daytrade_lab.research.downloads import fetch_dvol, http_get

    last = int(dvol_t[-1]) if len(dvol_t) else 0
    try:
        extra = fetch_dvol(
            http_get(), "BTC", datetime.fromtimestamp(last + 1, UTC), datetime.now(UTC)
        )
    except (httpx.HTTPError, RuntimeError, ValueError) as e:
        say(f"DVOL after {datetime.fromtimestamp(last, UTC)} not fetched ({e}): no sigma there")
        return dvol_t, dvol
    new = [(r[0] // 1000, r[4]) for r in extra if r[0] // 1000 > last]
    if not new:
        return dvol_t, dvol
    return np.r_[dvol_t, [t for t, _ in new]], np.r_[dvol, [v for _, v in new]]


def live_rows(
    store: ResearchStore, cache: Path, url: str, say: Callable[[str], None]
) -> tuple[list[Row], dict[str, Any]] | None:
    got = di.fetch_live(cache, di.LIVE_FIRST, date.today(), url, say)
    if got is None:
        return None
    journals, bars = got
    base = di.live_rows(journals, bars)
    a = datetime.fromtimestamp(int(bars.t[0]), UTC) - timedelta(days=HTF_WARM_DAYS)
    htf = concat(store.load(BINANCE_SPOT, THIRTY, a, None), bars)
    days = sorted({date.fromisoformat(r.day) for r in base})
    dvol_t, dvol = extend_dvol(*store.load_dvol(), say)
    sig = sigma_dvol(dvol_t, dvol, bars, days)
    shadow = fetch_shadow(cache, di.LIVE_FIRST, date.today(), url, say)
    memory = fetch_memory(cache, url, say)
    refills = None if shadow is None else refills_of(shadow)
    icebergs = [] if memory is None else iceberg_marks(memory)
    if refills is not None:
        refills += icebergs
    dxy, nq = live_slots(cache, LIVE_XM_FIRST, date.today(), url, say)
    uvxy = fetch_xmarkets(cache, "UVXYUSDT", LIVE_XM_FIRST, date.today(), url, say)
    vix = None
    if uvxy:
        vs_, vc = bucket_closes(uvxy, 300, False, "us_cash")
        vix = (vs_, vc, "live: UVXY index (Binance, recorder), a VIX-futures proxy")
    rows, side = featurize(base, Inputs(bars, htf, sig, refills, dxy, nq, vix))
    side["refills"] = 0 if refills is None else len(refills)
    side["icebergs"] = len(icebergs)
    side["memory_since"] = None if memory is None else memory.get("since")
    return rows, side


def tables_of(rows: Sequence[Row], cuts: Cuts) -> dict[str, list[tuple[str, dict[str, Stat]]]]:
    own: Pick = lambda r: r.d.direction  # noqa: E731
    dfn: Pick = defence

    def with_trend(tf: str) -> Bucketer:
        def f(r: Row) -> str | None:
            t = trend(r, tf, "strict", cuts)
            if t is None or r.d.direction is None:
                return None
            if t == "unclear":
                return f"{r.d.direction}: unclear"
            return f"{r.d.direction}: {'with' if dir_of(t) == r.d.direction else 'against'}"

        return f

    def size(r: Row) -> str | None:
        b, h = big(r, False), big(r, True)
        if b is None or h is None:
            return None
        return "big body" if b else "big high-low, small body" if h else "small"

    def score(r: Row) -> str | None:
        s = chop_score(r, cuts)
        return None if s is None else str(s)

    def wait(r: Row) -> str | None:
        s = chop_score(r, cuts)
        return None if s is None else "wait (>= 3)" if s >= CHOP_WAIT else "trade (< 3)"

    def sig_w(r: Row) -> str | None:
        band = _widths_band(r.f.sigma_widths)
        return None if band is None or r.f.sigma_k is None else f"{abs(r.f.sigma_k)} sigma, {band}"

    return {
        "A-trend-1h": buckets(rows, "dec", with_trend("1h"), own, "1h"),
        "A-trend-4h": buckets(rows, "dec", with_trend("4h"), own, "4h"),
        "B1-unclear": buckets(rows, "wall", lambda r: trend(r, "1h", "strict", cuts), dfn, "1h"),
        "B3-widths": buckets(rows, "wall", sig_w, dfn, "sigma"),
        "B3-bp": buckets(rows, "wall", lambda r: _bp_band(r.f.sigma_mid_bp), dfn, "sigma bp"),
        "B4-size": buckets(rows, "range", size, candle_dir, "size"),
        "B5-dec": buckets(rows, "dec", lambda r: r.f.wy_phase, own, "phase"),
        "B5-def": buckets(rows, "wall", lambda r: r.f.wy_phase, dfn, "phase"),
        "B5-va": buckets(
            rows, "dec", lambda r: r.f.wy_phase if r.f.wy_wall_in_va else None, own, "phase in VA"
        ),
        "B63-score": buckets(rows, "dec", score, own, "chop"),
        "B63-wait": buckets(rows, "dec", wait, own, "chop"),
    }


def _json(x: Any) -> Any:
    if isinstance(x, float):
        return round(x, 4) if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _json(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_json(v) for v in x]
    return x


def _stat_json(s: Stat) -> dict[str, Any]:
    d = asdict(s)
    d.pop("name")
    d["resolved"], d["share"] = s.resolved, s.share
    return dict(_json(d))


def study(
    store: ResearchStore,
    report: Path | None,
    cache: Path,
    direction_cache: Path,
    first: date = ps.FIRST,
    last: date = ps.LAST,
    report_only: bool = False,
    live: bool = True,
    url: str = di.LIVE_URL,
    say: Callable[[str], None] = print,
) -> int:
    bp = cache / f"rows-backtest-{first}-{last}.parquet"
    lp = cache / "rows-live.parquet"
    sidep = cache / f"side-{first}-{last}.json"
    if report_only:
        if not bp.exists() or not sidep.exists():
            say(f"{bp} is not cached: run without --report-only")
            return 1
    else:
        try:
            back, side = backtest_rows(store, direction_cache, cache, first, last, say)
        except ValueError as e:
            say(str(e))
            return 1
        save(back, bp)
        side_live: dict[str, Any] = {}
        if live:
            got = live_rows(store, cache, url, say)
            if got is not None:
                lrows, side_live = got
                save(lrows, lp)
        write_text(sidep, json.dumps(_json({"backtest": side, "live": side_live})))
    rows = load(bp) + (load(lp) if live and lp.exists() else [])
    side_all = json.loads(sidep.read_text())
    return finish(rows, side_all, report, first, last, say)


def finish(
    rows: list[Row],
    side: Mapping[str, Any],
    report: Path | None,
    first: date,
    last: date,
    say: Callable[[str], None] = print,
) -> int:
    cuts = cuts_of(rows)
    vs = variants(cuts)
    results = run_variants(rows, vs)
    ins = {x.variant.id: x.stats["in sample"] for x in results}
    combos = run_variants(rows, combinations(vs, ins))
    tables = tables_of(rows, cuts)
    looked = 2 * (len(results) + len(combos) + sum(len(v) for v in tables.values()))
    looked += 4  # the false-breakout rates, A and B, both halves
    parts = split(rows)
    brk: dict[str, dict[str, tuple[int, int]]] = {}
    for s, key in (("backtest (all days)", "backtest"), ("live", "live")):
        b = (side.get(key) or {}).get("breaks")
        if b:
            brk[s] = false_breaks([(str(p), bool(f)) for p, f in b])
    bs, lv = side.get("backtest") or {}, side.get("live") or {}
    notes = {
        "1 h trend": coverage(rows, "h1_slope_bp"),
        "4 h trend": coverage(rows, "h4_slope_bp"),
        "sigma": coverage(rows, "sigma_k") + " (backtest: the 0DTE ATM IV; live: DVOL)",
        "5-minute candle": coverage(rows, "c5_close"),
        "BTC aggression (taker side)": coverage(rows, "c5_buy")
        + f"; Binance spot days without it: {len(bs.get('spot_days') or [])}",
        "DOM refills / icebergs": coverage(rows, "refill_support")
        + f" (the backtest has no book; live: {lv.get('refills', 0)} refill/iceberg records, "
        f"{lv.get('icebergs', 0)} of them level memory 'iceberg?' marks, the memory kept since "
        f"{lv.get('memory_since')})",
        "Wyckoff phase": coverage(rows, "wy_phase"),
        "DXY state": coverage(rows, "dxy_ema_up"),
        "Nasdaq state": coverage(rows, "nq_stacked"),
        "VIX pivot (confirmed in the 15 min before)": coverage(rows, "vix_kind")
        + "; source: "
        + (
            ", ".join(
                f"{k}: {v['source']}"
                for k, v in ((k, (side.get(k) or {}).get("vix")) for k in ("backtest", "live"))
                if v
            )
            or "none"
        ),
        "chop score": ", ".join(
            f"{s} {sum(chop_score(r, cuts) is not None for r in universe(parts[s], 'dec'))}"
            for s in SAMPLES
        ),
    }
    vix = {k: (side.get(k) or {}).get("vix") for k in ("backtest", "live")}
    vix = {k: v for k, v in vix.items() if v}
    looked += sum(2 * 6 for v in vix.values()) + sum(3 for v in vix.values())
    text = render(rows, results, combos, tables, brk, cuts, looked, notes, vix, first, last)
    say(text)
    if report is not None:
        ps.write_single(report, text, KEY)
        body = {
            "updated": date.today().isoformat(),
            "first": str(first),
            "last": str(last),
            "oos_from": str(ps.OOS_FROM),
            "comparisons": looked,
            "cuts": asdict(cuts),
            "variants": [
                {
                    "id": x.variant.id,
                    "insight": x.variant.insight,
                    "universe": x.variant.universe,
                    "text": x.variant.text,
                    "verdict": x.verdict,
                    **{s: _stat_json(st) for s, st in x.stats.items()},
                }
                for x in [*results, *combos]
            ],
            "tables": {
                k: [{"bucket": b, **{s: _stat_json(st) for s, st in v.items()}} for b, v in t]
                for k, t in tables.items()
            },
            "false_breaks": brk,
            "coverage": notes,
            "columns": [*(f.name for f in fields(DecisionRow)), *(f"f_{c}" for c in FEATURES)],
        }
        write_text(
            report.with_suffix(".json"),
            json.dumps(_json(body), indent=2, ensure_ascii=False) + "\n",
        )
    return 0
