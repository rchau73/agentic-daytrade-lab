"""The shadow runner (#178): the detector and the simulator on the recorders' stores, journaled.

`ShadowRunner(stores, journal, settings)` holds the stores (read only) and the journal: no order
client, and nothing in this package imports one (`tests/test_shadow.py` checks both). The bot's
loop calls `tick(now)` after its own work; a failure here is logged and never reaches the bot.

Each **30-second close** the candle recorder wrote (once the flow recorder wrote its last second,
or 2 s later, as the bot waits), in this order:

1. the open shadow trade takes the candle (`simulator.on_close`): its exits and stop moves;
2. a waiting signal takes it (`simulator.on_close_pending`): entered, expired or invalidated;
3. the detector reads the window (`defended.detect`); a signal waits for its entry when no
   shadow trade is open or waiting, else it is journaled as skipped.

Everything a close reads is read **as of that close** (the candles, the walls row, the day's
sigma and book, the flow seconds, the settings), and every line is stamped with the close's
time, so a replay of a recorded day writes the same lines as the live run (`replay`).

**Journal lines** (`shadow: true`; `id` and `trade` are the shadow id, a string such as
`S-1797595290-440000`, never the int number of a live trade, so the books, the Detail page and
the restart never count them). They follow the analyst's contract (#180, `analyst/trades.py`):
a signal carries `setup` "defended level", `side`, `score`, `reason` and `regime`; an entry its
`price` and `stop`; each exit its `exit` word ("partial", "stop", "break-even stop", "runner
trail stop"...), `price`, `r` and `pnl_btc` (after fees), the last one `final` with `mae_r` and
`mfe_r`:

| `event`         | when                                                                  |
|-----------------|-----------------------------------------------------------------------|
| `shadow signal` | a defended level (`status` new, skipped), or a waiting one that ends  |
|                 | (`status` expired, invalidated); the score, the reason, the evidence |
| `shadow entry`  | the hypothetical fill: entry, stop, R, size in USD and BTC            |
| `shadow update` | its stop moved: to break-even, or the runner's trail                  |
| `shadow exit`   | a hypothetical exit (`label`, its R); the last one (`final`) carries   |
|                 | the result in R and in BTC after fees                                 |

Every line about a trade carries its `state`: a restart reads the last one back and goes on.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from agentic_daytrade_lab.bot.journal import BotJournal, parse_time
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import Swing, known_swings, swings
from agentic_daytrade_lab.data.store import SigmaStore
from agentic_daytrade_lab.shadow import defended, simulator
from agentic_daytrade_lab.shadow.defended import Level, Signal
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.shadow.simulator import Pending, ShadowTrade

log = logging.getLogger(__name__)

SETUP = "defended level"
"""The setup's name as the analyst (#180, `analyst/trades.py`) reads it."""
SIGNAL = "shadow signal"
ENTRY = "shadow entry"
UPDATE = "shadow update"
EXIT = "shadow exit"
EVENTS = (SIGNAL, ENTRY, UPDATE, EXIT)
FLOW_WAIT = timedelta(seconds=2)
RESUME_AT_MOST = timedelta(hours=1)
"""A restart steps an open shadow trade through the closes it missed, at most this far back."""

FlowSource = Callable[[datetime, datetime], list[FlowRow]]
"""The flow seconds that start in [start, end) and had closed by `end`."""


class SettingsSource(Protocol):
    def current(self, now: datetime) -> DefendedSettings: ...


class ShadowRunner:
    """Defended levels in shadow mode for one asset: stores and a journal in, journal lines out."""

    def __init__(
        self,
        stores: Stores,
        journal: BotJournal,
        settings: SettingsSource,
        *,
        flow: FlowSource | None = None,
        since: datetime | None = None,
    ) -> None:
        self.stores = stores
        self.journal = journal
        self.settings = settings
        self.flow: FlowSource = flow or self._stored_flow
        self.since = since
        """Start from the closes after this time (a replay); None: after the last closed one."""
        self.sigma = SigmaStore(stores.root)
        self.last_30s: datetime | None = None
        self.window: list[Candle] = []
        self.trade: ShadowTrade | None = None
        self.pending: Pending | None = None
        self._levels_at: datetime | None = None
        self._structural: list[tuple[float, str]] = []
        self._swings: list[Swing] = []

    # --- the clock --------------------------------------------------------------------------

    def tick(self, now: datetime) -> None:
        """Every close written since the last one; never raises (the bot's loop calls it)."""
        try:
            self._tick(now)
        except Exception:
            log.exception("shadow: tick failed; the next one reads again")

    def _tick(self, now: datetime) -> None:
        if self.last_30s is None:
            self._start(now)
        assert self.last_30s is not None
        if now < self.last_30s + THIRTY_S:
            return
        found = self.stores.closed(THIRTY_S, self.last_30s, now)
        if not found:
            return
        flow_end = self.stores.flow_end()
        newest = found[-1].end
        if (flow_end is None or flow_end < newest) and now < newest + FLOW_WAIT:
            return  # its last second's flow is not written yet
        for candle in found:
            self.on_close(candle)

    def _start(self, now: datetime) -> None:
        resume = self._restore(now)
        if self.since is not None:
            self.last_30s = bucket_start(self.since, THIRTY_S)
        elif resume is not None:
            self.last_30s = max(resume, bucket_start(now, THIRTY_S) - RESUME_AT_MOST)
        else:
            last = self.stores.last_closed(THIRTY_S, now)
            self.last_30s = last.end if last else bucket_start(now, THIRTY_S)

    # --- one close ----------------------------------------------------------------------------

    def on_close(self, candle: Candle) -> None:
        self.last_30s = candle.end
        settings = self.settings.current(candle.end)
        if not settings.enabled:
            return
        self._extend_window(candle, settings)
        before = self.window[:-1]
        rows_cache: list[list[FlowRow]] = []

        def rows() -> list[FlowRow]:
            if not rows_cache:
                rows_cache.append(self.flow(candle.start, candle.end))
            return rows_cache[0]

        self._read_levels(candle.end, settings)
        if self.trade is not None:
            self._step_trade(self.trade, candle, before, rows(), settings)
        elif self.pending is not None:
            self._step_pending(self.pending, candle, settings)
        levels = defended.candidate_levels(self._structural, candle.close, settings)
        if not self._may_reject(candle, levels, settings):
            return
        walls = self.stores.walls_at(candle.end)
        signal = defended.detect(self.window, levels, rows(), walls, settings)
        if signal is not None:
            self._on_signal(signal, levels, settings)

    def _may_reject(self, candle: Candle, levels: Sequence[Level], s: DefendedSettings) -> bool:
        """A cheap first look: does the candle reach any level at all (most closes do not)?"""
        return any(
            candle.low - defended.tolerance(lv.price, s)
            <= lv.price
            <= candle.high + defended.tolerance(lv.price, s)
            for lv in levels
        )

    def _extend_window(self, candle: Candle, settings: DefendedSettings) -> None:
        start = candle.end - timedelta(minutes=settings.test_window_minutes)
        if not self.window or self.window[-1].end != candle.start:
            self.window = self.stores.closed(THIRTY_S, start, candle.end)
            if not self.window or self.window[-1].end != candle.end:
                self.window.append(candle)
        else:
            self.window.append(candle)
        while self.window and self.window[0].start < start:
            self.window.pop(0)

    def _read_levels(self, now: datetime, settings: DefendedSettings) -> None:
        """The 5-minute levels and swings, read again at each 5-minute close (or a new day)."""
        key = bucket_start(now, FIVE_MIN)
        if self._levels_at == key:
            return
        self._levels_at = key
        self._structural, self._swings = structural_at(self.stores, self.sigma, now, settings)

    def _stored_flow(self, start: datetime, end: datetime) -> list[FlowRow]:
        """The recent rows the flow recorder rewrites every second, else the day's parts."""
        recent = [
            r
            for r in self.stores.flow.read_recent(self.stores.instrument)
            if start <= r.time < end and r.end <= end
        ]
        if recent and recent[0].time <= start:
            return recent
        stored = self.stores.flow.read_features(self.stores.instrument, start, end)
        by_time = {r.time: r for r in stored if r.end <= end}
        by_time.update({r.time: r for r in recent})
        return [by_time[t] for t in sorted(by_time)]

    # --- the signal, the entry and the trade --------------------------------------------------

    def _on_signal(self, signal: Signal, levels: Sequence[Level], s: DefendedSettings) -> None:
        status, why = "new", None
        if signal.against_gamma and signal.score < s.high_score:
            status = "skipped"
            why = f"against the gamma rule with a score below {s.high_score:g}"
        elif self.trade is not None:
            status, why = "skipped", f"shadow trade {self.trade.id} is open"
        elif self.pending is not None:
            status, why = "skipped", f"signal {self.pending.id} is waiting for its entry"
        waiting = simulator.pending(signal, levels, s) if status == "new" else None
        self.pending = waiting or self.pending
        self._write(
            signal.time,
            SIGNAL,
            id=signal.id,
            status=status,
            why=why,
            setup=SETUP,
            side=signal.side,
            kind=signal.kind,
            level=signal.level.price,
            level_names=list(signal.level.names),
            tests=len(signal.tests),
            test_times=[t.start for t in signal.tests],
            extreme=signal.extreme,
            score=signal.score,
            reason=signal.reason,
            signs=[asdict(sign) for sign in signal.signs],
            rejection={
                "start": signal.rejection.start,
                "open": signal.rejection.open,
                "high": signal.rejection.high,
                "low": signal.rejection.low,
                "close": signal.rejection.close,
            },
            trigger=waiting.trigger if waiting else None,
            stop=waiting.stop if waiting else None,
            target=waiting.target if waiting else None,
            inside_wall_range=signal.inside_wall_range,
            against_gamma=signal.against_gamma,
            regime=signal.regime,
            pending=waiting.record() if waiting else None,
        )

    def _step_pending(self, p: Pending, candle: Candle, s: DefendedSettings) -> None:
        p, outcome = simulator.on_close_pending(p, candle, s)
        self.pending = p
        if outcome == "wait":
            return
        self.pending = None
        if outcome != "enter":
            why = (
                f"no 30 s close beyond {p.trigger:,.1f} within {s.entry_window_candles} candles"
                if outcome == "expired"
                else f"a 30 s close at {candle.close:,.1f} beyond the stop {p.stop:,.1f}"
            )
            self._write(candle.end, SIGNAL, id=p.id, status=outcome, why=why, side=p.side)
            return
        book = self.stores.books.read(self.stores.asset, candle.end.date())
        b_usd = book.b_usd if book is not None else None
        b_btc = book.b_btc if book is not None else None
        amount, note = simulator.size(p, candle.close, b_usd, b_btc, s)
        trade = simulator.enter(p, candle, amount, note, s)
        self.trade = trade
        self._write(
            candle.end,
            ENTRY,
            id=trade.id,
            side=trade.side,
            price=trade.entry,
            trigger=p.trigger,
            stop=trade.stop,
            risk=trade.risk,
            amount_usd=trade.amount_usd,
            amount_btc=trade.amount_usd / trade.entry if trade.amount_usd else None,
            size_note=trade.size_note,
            score=trade.score,
            target=trade.target,
            reason=(
                f"a 30 s close at {candle.close:,.1f} beyond the entry stop {p.trigger:,.1f}: "
                f"entry; "
                f"stop {trade.stop:,.1f} beyond the defended extreme {p.extreme:,.1f}, "
                f"R {trade.risk:,.1f} USD"
            ),
            state=trade.record(),
        )

    def _step_trade(
        self,
        trade: ShadowTrade,
        candle: Candle,
        before: Sequence[Candle],
        rows: Sequence[FlowRow],
        s: DefendedSettings,
    ) -> None:
        after, legs, note = simulator.on_close(trade, candle, before, rows, self._swings, s)
        self.trade = None if after.closed else after
        if after.stop != trade.stop and not after.closed:
            moved_to_entry = after.breakeven and not trade.breakeven
            why = f"break-even at +{s.breakeven_r:g}R" if moved_to_entry else note
            self._write(
                candle.end,
                UPDATE,
                id=after.id,
                side=after.side,
                stop=after.stop,
                old_stop=trade.stop,
                reason=why,
                state=after.record(),
            )
        for i, leg in enumerate(legs):
            final = after.closed and i == len(legs) - 1
            btc = simulator.leg_btc(after, leg, s)
            extra: dict[str, Any] = {}
            if final:
                done = simulator.result(after, s)
                extra = {
                    "result_r": done.r,
                    "result_btc": done.pnl_btc,
                    "fees_btc": done.fees_btc,
                    "mae_r": after.worst_r,
                    "mfe_r": round(after.best_r, 4),
                }
            self._write(
                candle.end,
                EXIT,
                id=after.id,
                side=after.side,
                label=leg.label,
                exit=exit_word(leg.label, after.runner),
                price=leg.price,
                fraction=leg.fraction,
                r=leg.r,
                pnl_btc=None if btc is None else round(btc[0], 8),
                final=final,
                note=note,
                runner=after.runner,
                state=after.record(),
                **extra,
            )

    # --- the journal --------------------------------------------------------------------------

    def _write(self, at: datetime, event: str, **fields: Any) -> None:
        # `trade` is the shadow id, a string: the books and the restart read only int numbers
        self.journal.write(at, event, shadow=True, trade=fields["id"], **fields)

    def _restore(self, now: datetime) -> datetime | None:
        """The open shadow trade, or the waiting signal, the journal left; the time of its last
        line (where the runner goes on), or None."""
        found = open_shadow(self.journal, now)
        if found is None:
            return None
        state, at = found
        if isinstance(state, Pending):
            self.pending = state
        else:
            self.trade = state
        return at


def open_shadow(
    journal: BotJournal, now: datetime
) -> tuple[Pending | ShadowTrade, datetime] | None:
    """The open shadow trade, or the waiting signal, of the journal's last two days, with the
    time of its last line; None when there is none (or it cannot be read back)."""
    last: dict[str, dict[str, Any]] = {}
    today = now.astimezone(UTC).date()
    for day in (today - timedelta(days=1), today):
        for record in shadow_lines(journal, day):
            last[str(record.get("id"))] = record
    open_: list[dict[str, Any]] = []
    for record in last.values():
        event, state = record.get("event"), record.get("state")
        if event in (ENTRY, UPDATE) or (event == EXIT and not record.get("final")):
            if isinstance(state, dict):
                open_.append(record)
        elif event == SIGNAL and record.get("status") == "new" and record.get("pending"):
            open_.append(record)
    if not open_:
        return None
    record = max(open_, key=lambda r: str(r.get("time")))
    try:
        found: Pending | ShadowTrade = (
            Pending.from_record(record["pending"])
            if record.get("event") == SIGNAL
            else ShadowTrade.from_record(record["state"])
        )
    except (KeyError, TypeError, ValueError):
        log.warning("shadow: could not read back %s", record.get("id"))
        return None
    return found, parse_time(str(record["time"]))


def structural_at(
    stores: Stores, sigma_store: SigmaStore, now: datetime, settings: DefendedSettings
) -> tuple[list[tuple[float, str]], list[Swing]]:
    """The structural levels and the known 5-minute swings at `now`, from closed data only:
    the 5-minute candles of the previous UTC day (or the swing lookback) and the day's sigma
    row once it was recorded."""
    midnight = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    first = min(midnight - timedelta(days=1), now - timedelta(hours=settings.swing_lookback_hours))
    start = first - FIVE_MIN * settings.swing_fractal
    candles_5m = stores.closed(FIVE_MIN, start, now)
    sigma = sigma_store.read(stores.asset, midnight.date())
    if sigma is not None and sigma.time > now:
        sigma = None
    structural = defended.structural_levels(
        candles_5m,
        now,
        settings,
        day_open=sigma.open if sigma is not None else None,
        sigma_levels=sigma.levels if sigma is not None else None,
    )
    fractal = settings.swing_fractal
    return structural, known_swings(swings(candles_5m, fractal, fractal), now)


RUNNER_WORDS = {
    "trail": "runner trail stop",
    "target": "runner target",
    "max time": "runner max time",
}


def exit_word(label: str, runner: bool) -> str:
    """The `exit` word the analyst reads: "runner" in a runner's exit, "stop" in a stop's."""
    if label == "break-even":
        return "break-even stop"
    if runner and label in RUNNER_WORDS:
        return RUNNER_WORDS[label]
    return label


def shadow_lines(journal: BotJournal, day: date) -> list[dict[str, Any]]:
    """The day's shadow lines, in the order they were written."""
    return [r for r in journal.lines(day) if r.get("shadow") is True and r.get("event") in EVENTS]


def replay(
    stores: Stores,
    journal: BotJournal,
    settings: SettingsSource,
    start: datetime,
    end: datetime,
    *,
    flow: FlowSource | None = None,
) -> ShadowRunner:
    """Every 30 s close in [start, end) through a fresh runner, as the live loop would see them:
    each close is handled `FLOW_WAIT` after it ended. Returns the runner (its open state)."""
    runner = ShadowRunner(stores, journal, settings, flow=flow, since=start)
    for candle in stores.closed(THIRTY_S, start, end):
        runner.tick(candle.end + FLOW_WAIT)
    return runner
