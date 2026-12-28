"""The Performance page (#155): `GET /api/performance?period=…&unit=btc|usd`.

The bot's accumulated P&L, its coin balance and its closed trades over a period, computed here
(ADR 0008: the server computes, the browser draws):

- **The equity:** one snapshot a minute (`data/store.py`, `AccountStore`), written by the books
  service from the minute's account reading (`books.snapshot_of`). Before the first snapshot,
  each day's book (`books.py`, 00:00 UTC, or late) is one point: its balance in the coin and in
  USD. So `all` starts at the first book, and any period reaching back before the snapshots is
  filled in from the books.
- **The P&L:** the equity at each point less the equity at the period's first point, in the coin
  or in USD; deposits the books keep out of the P&L (`Transfer.excluded`) are taken out, as the
  books do. USD is the equity in USD: it carries the coin's price move on the balance, the coin
  does not, which is why the books measure the day and the week in the coin (C3-C5, #168).
- **The buckets:** the points are thinned to the finest bucket that leaves at most `MAX_POINTS`
  (the last point of each bucket, at its own time); the drawdown is taken on every point.
- **The trades:** the journal's closed trades whose last fill is in the period, as markers, net
  of fees (#215: the exchange's fee per fill when journaled, else estimated), with the gross and
  the fees.
- **The tiles:** the period's P&L (coin, USD, % of today's B in the coin), the trades and the win
  rate, the largest drawdown, and today's and this week's P&L against the books' target and
  drawdown in BTC (#168), the top bar's figures (`account.account_data`, through the
  constitution). The period's fees, and today's: the trades closed since 00:00 UTC (gross, fees,
  net) against the account's change since 00:00, the remainder "funding & other" (#215).

**Counted only (#227, PRD C12).** Test trades (`mode: "test"` in the journal) count in nothing
above: each point of the line has the test trades' net P&L since the line's start taken off
(their fills, `mode_ledger.py`, and the open test trade's floating P&L at that point, from the
snapshot), the trades, the win rate and the fees are the counted trades', and today's and the
week's P&L are the books' counted ones. The **Test panel** (`PerformanceData.test`) has the test
trades closed in the period, their net P&L and fees, the wins, and the test limits used today
and this week (-0.5 % and -1.5 % of B, `constitution.c12_limits`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.bot.journal import TEST_MODE
from agentic_daytrade_lab.bot.trading_mode import read_mode
from agentic_daytrade_lab.data.candles import bucket_start
from agentic_daytrade_lab.data.store import AccountStore, EquitySnapshot
from agentic_daytrade_lab.monitor.account import AccountReading, account_data
from agentic_daytrade_lab.monitor.books import (
    BooksStore,
    Transfer,
    books_state,
    midnight,
    week_start,
)
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.mode_ledger import LedgerReader, ModeLedger
from agentic_daytrade_lab.monitor.schema import (
    AccountData,
    FeeSource,
    FeesToday,
    JournalTradeData,
    LimitProgress,
    PerformanceData,
    PerformancePeriod,
    PerformancePoint,
    PerformanceTest,
    PerformanceTiles,
    PerformanceTrade,
    PerformanceUnit,
    PointSource,
)
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, c12_limits

PERIODS: dict[PerformancePeriod, timedelta | None] = {
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "8h": timedelta(hours=8),
    "12h": timedelta(hours=12),
    "1d": timedelta(days=1),
    "2d": timedelta(days=2),
    "3d": timedelta(days=3),
    "1w": timedelta(days=7),
    "1M": timedelta(days=30),
    "all": None,
}
"""Each period's span back from now; `all` from the first book."""
BUCKETS = tuple(timedelta(minutes=m) for m in (1, 2, 5, 10, 15, 30, 60, 120, 240, 360, 720, 1440))
MAX_POINTS = 400
"""At most this many buckets on the line: enough for a 1,000 px chart, light to send."""
STALE_AFTER = timedelta(minutes=3)
"""A snapshot is taken every minute: older than three, the recorder missed two."""

NO_SNAPSHOTS = (
    "No equity snapshots yet: the books service stores one a minute; until then the line is the "
    "daily books (00:00 UTC)"
)
NO_TODAY = "Today's P&L: no equity snapshot today to measure it with"
NO_B = "% of B: no B in today's book"


@dataclass(frozen=True)
class _Equity:
    time: datetime
    coin: float
    usd: float | None
    balance: float
    source: PointSource
    open_coin: float = 0.0  # the open position's floating P&L at the point (a book's: unknown)
    open_usd: float = 0.0


def bucket_for(span: timedelta) -> timedelta:
    """The finest bucket that leaves at most `MAX_POINTS` on a span."""
    for bucket in BUCKETS:
        if span / bucket <= MAX_POINTS:
            return bucket
    return BUCKETS[-1]


def max_drawdown(values: Sequence[float]) -> float | None:
    """The largest fall from a peak to a later trough, as a negative number (0: none)."""
    if not values:
        return None
    peak, worst = values[0], 0.0
    for value in values:
        peak = max(peak, value)
        worst = min(worst, value - peak)
    return worst


def thin(times: Sequence[datetime], bucket: timedelta) -> list[int]:
    """The indexes kept: the first point (the line's 0), then the last point of each bucket."""
    if not times:
        return []
    last: dict[datetime, int] = {}
    for i in range(1, len(times)):
        last[bucket_start(times[i], bucket)] = i
    return [0, *(last[k] for k in sorted(last))]


class Performance:
    """The Performance page's figures for one asset: the books, the equity snapshots and the
    journal (all read only). A store left None reads as empty."""

    def __init__(
        self,
        asset: str,
        books: BooksStore | None = None,
        snapshots: AccountStore | None = None,
        journal: JournalReader | None = None,
        config: ConstitutionConfig | None = None,
        ledger: LedgerReader | None = None,
        settings_root: Path | None = None,
    ) -> None:
        self.asset = asset
        self.books = books
        self.snapshots = snapshots
        self.journal = journal
        self.config = config or ConstitutionConfig()
        if ledger is None and journal is not None:
            ledger = LedgerReader(journal.journal.root, asset, journal.taker_fee)
        self.ledger = ledger
        """The test trades' P&L (#227): what the counted figures leave out."""
        self.settings_root = settings_root
        """Where the owner's switch is read for the Test panel; None: not read."""

    def read(
        self, period: PerformancePeriod, unit: PerformanceUnit, now: datetime
    ) -> PerformanceData:
        span = PERIODS[period]
        since = None if span is None else now - span
        book_days = self.books.days(self.asset) if self.books is not None else []
        snap_days = self.snapshots.days(self.asset) if self.snapshots is not None else []
        first_snap = last_snap = None
        if self.snapshots is not None and snap_days:
            first_snap = _edge(self.snapshots.read_day(self.asset, snap_days[0]), first=True)
            last_snap = _edge(self.snapshots.read_day(self.asset, snap_days[-1]), first=False)

        series = self._books_before(book_days, first_snap, since)
        if self.snapshots is not None and first_snap is not None:
            start = since if since is not None else first_snap.time
            snaps = self.snapshots.read(self.asset, start, now + timedelta(seconds=1))
            series += [_from_snapshot(s) for s in snaps]
        series.sort(key=lambda e: e.time)

        missing: list[str] = []
        if not snap_days and book_days:
            missing.append(NO_SNAPSHOTS)
        today_reading = None
        if last_snap is not None and last_snap.time.date() == now.date():
            today_reading = _reading(last_snap)
        elif book_days:
            missing.append(NO_TODAY)
        first_day = series[0].time.date() if series else now.date()
        test = self._ledger(min(first_day, week_start(now.date())), now.date())
        inputs = None
        account: AccountData | None = None
        if self.books is not None:
            inputs = books_state(self.books, self.asset, now, today_reading, test)
            account = account_data(today_reading, inputs, now, self.config)
            missing.extend(m for m in account.missing if m not in missing)
        b = account.b if account is not None else None
        b_btc = account.b_btc if account is not None else None

        pnl_coin, pnl_usd = self._pnl(series, now, test)
        values = pnl_coin if unit == "btc" else pnl_usd
        kept = thin([e.time for e in series], self._bucket(span, series, now))
        points = [
            PerformancePoint(
                time=series[i].time,
                pnl=float(value),
                balance=round(series[i].balance, 8),
                source=series[i].source,
            )
            for i in kept
            if (value := values[i]) is not None
        ]
        trades, test_trades = self._trades(series, since, now, points)
        closed = [t for t in trades if t.pnl_usd is not None]
        wins = sum(1 for t in closed if (t.pnl_usd or 0.0) > 0)
        losses = sum(1 for t in closed if (t.pnl_usd or 0.0) < 0)
        last_coin = pnl_coin[-1] if pnl_coin else None
        last_usd = pnl_usd[-1] if pnl_usd else None
        fees = [t for t in trades if t.fees_btc is not None]
        if b is None and book_days:
            missing.append(NO_B)
        coin_values = [v for v in pnl_coin if v is not None]
        usd_values = [v for v in pnl_usd if v is not None]
        drawdown_coin = max_drawdown(coin_values)
        drawdown_usd = max_drawdown(usd_values)
        tiles = PerformanceTiles(
            pnl_btc=last_coin,
            pnl_usd=last_usd,
            pnl_b_pct=None if last_coin is None or not b_btc else round(last_coin / b_btc * 100, 3),
            b=b,
            b_btc=b_btc,
            trades=len(trades),
            wins=wins,
            losses=losses,
            win_rate_pct=None if not closed else round(wins / len(closed) * 100, 1),
            max_drawdown_btc=None if drawdown_coin is None else round(drawdown_coin, 8),
            max_drawdown_usd=None if drawdown_usd is None else round(drawdown_usd, 2),
            today=_day_progress(account, self.config),
            week=_week_progress(account, self.config),
            fees_usd=_sum([t.fees_usd for t in fees], 2) if fees else None,
            fees_btc=_sum([t.fees_btc for t in fees], 8) if fees else None,
            fees_today=self._fees_today(account, now),
        )
        age = None if last_snap is None else (now - last_snap.time).total_seconds()
        return PerformanceData(
            asset=self.asset,
            period=period,
            unit=unit,
            as_of=now,
            start=series[0].time if series else since,
            bucket_s=int(self._bucket(span, series, now).total_seconds()),
            points=points,
            trades=trades,
            tiles=tiles,
            books_found=bool(book_days),
            snapshots_found=bool(snap_days),
            first_book=book_days[0].isoformat() if book_days else None,
            first_snapshot=None if first_snap is None else first_snap.time,
            last_snapshot=None if last_snap is None else last_snap.time,
            age_s=age,
            stale=age is not None and age > STALE_AFTER.total_seconds(),
            stale_after_s=STALE_AFTER.total_seconds(),
            missing=missing,
            test=self._test(test_trades, account),
        )

    def _ledger(self, first: date, last: date) -> ModeLedger | None:
        if self.ledger is None:
            return None
        try:
            return self.ledger.read(first, last)
        except (OSError, ValueError):
            return None

    def _test(self, trades: list[PerformanceTrade], account: AccountData | None) -> PerformanceTest:
        """The Test panel (#227): the test trades of the period and the test limits used."""
        closed = [t for t in trades if t.pnl_btc is not None]
        b_btc = None if account is None else account.b_btc
        limits = c12_limits(b_btc, self.config) if b_btc else None
        today = None if account is None else account.test_day_pnl_btc
        week = None if account is None else account.test_week_pnl_btc
        daily = None if limits is None else limits.daily_drawdown
        weekly = None if limits is None else limits.weekly_drawdown
        mode = None if self.settings_root is None else read_mode(self.settings_root).mode
        return PerformanceTest(
            mode=mode,
            trades=trades,
            wins=sum(1 for t in closed if (t.pnl_btc or 0.0) > 0),
            losses=sum(1 for t in closed if (t.pnl_btc or 0.0) < 0),
            pnl_btc=_sum([t.pnl_btc for t in trades], 8),
            pnl_usd=_sum([t.pnl_usd for t in trades], 2),
            fees_btc=_sum([t.fees_btc for t in trades], 8),
            fees_usd=_sum([t.fees_usd for t in trades], 2),
            today_btc=today,
            today_usd=None if account is None else account.test_day_pnl,
            week_btc=week,
            week_usd=None if account is None else account.test_week_pnl,
            daily_limit_pct=self.config.test_daily_drawdown_pct * 100,
            weekly_limit_pct=self.config.test_weekly_drawdown_pct * 100,
            daily_limit_btc=daily,
            weekly_limit_btc=weekly,
            of_daily_pct=_share(today, daily, False),
            of_weekly_pct=_share(week, weekly, False),
            daily_reached=None if today is None or daily is None else today <= daily,
            weekly_reached=None if week is None or weekly is None else week <= weekly,
        )

    def _books_before(
        self, days: list[date], first_snap: EquitySnapshot | None, since: datetime | None
    ) -> list[_Equity]:
        """Each book's balance as one point, for the days before the first snapshot."""
        if self.books is None:
            return []
        out = []
        for day in days:
            if since is not None and midnight(day) + timedelta(days=1) <= since:
                continue
            book = self.books.read(self.asset, day)
            if book is None:
                continue
            at = book.taken_at or midnight(day)
            if first_snap is not None and at >= first_snap.time:
                continue
            if since is not None and at < since:
                continue
            out.append(
                _Equity(at, book.balance_coin, book.day_start_balance, book.balance_coin, "book")
            )
        return out

    def _pnl(
        self, series: list[_Equity], now: datetime, test: ModeLedger | None = None
    ) -> tuple[list[float | None], list[float | None]]:
        """Each point's P&L from the first, less the deposits kept out of it since then and the
        test trades' net P&L since then (#227: their fills, and the open test trade's floating
        P&L at the point less at the first)."""
        if not series:
            return [], []
        base = series[0]
        base_open = (0.0, 0.0)
        if test is not None and test.open_at(base.time):
            base_open = (base.open_coin, base.open_usd)
        deposits = [t for t in self._transfers(base.time.date(), now.date()) if t.excluded]
        deposits = [t for t in deposits if t.time > base.time]
        coin: list[float | None] = []
        usd: list[float | None] = []
        for point in series:
            before = [t for t in deposits if t.time <= point.time]
            test_coin = test_usd = 0.0
            if test is not None:
                test_coin, test_usd = test.realized(base.time, point.time)
                if test.open_at(point.time):
                    test_coin, test_usd = test_coin + point.open_coin, test_usd + point.open_usd
                test_coin, test_usd = test_coin - base_open[0], test_usd - base_open[1]
            taken_coin = sum(t.amount_coin for t in before) + test_coin
            coin.append(round(point.coin - taken_coin - base.coin, 8))
            if point.usd is None or base.usd is None:
                usd.append(None)
            else:
                taken = sum(t.amount_usd or 0.0 for t in before) + test_usd
                usd.append(round(point.usd - taken - base.usd, 2))
        return coin, usd

    def _transfers(self, first: date, last: date) -> list[Transfer]:
        if self.books is None:
            return []
        return [
            t
            for n in range((last - first).days + 1)
            for t in self.books.transfers(self.asset, first + timedelta(days=n))
        ]

    def _bucket(self, span: timedelta | None, series: list[_Equity], now: datetime) -> timedelta:
        if span is not None:
            return bucket_for(span)
        return bucket_for(now - series[0].time) if series else BUCKETS[0]

    def _trades(
        self,
        series: list[_Equity],
        since: datetime | None,
        now: datetime,
        points: list[PerformancePoint],
    ) -> tuple[list[PerformanceTrade], list[PerformanceTrade]]:
        """The closed trades whose last fill is in the period, each on the chart point at or
        after its close (the last point when none is): the counted ones, then the test ones
        (#227)."""
        start = since if since is not None else (series[0].time if series else None)
        if self.journal is None or start is None or not points:
            return [], []
        out: list[PerformanceTrade] = []
        test: list[PerformanceTrade] = []
        for trade in self.journal.trades(start.date(), now.date()):
            closed = trade.last_fill
            if trade.status != "closed" or closed is None or not start <= closed <= now:
                continue
            at = next((p.time for p in points if p.time >= closed), points[-1].time)
            (test if trade.mode == TEST_MODE else out).append(
                PerformanceTrade(
                    trade_id=trade.trade_id,
                    side=trade.side,
                    closed_at=closed,
                    at=at,
                    day=closed.astimezone(UTC).date().isoformat(),
                    pnl_usd=trade.pnl_usd,
                    pnl_btc=trade.pnl_btc,
                    pnl_b_pct=trade.pnl_b_pct,
                    gross_pnl_usd=trade.gross_pnl_usd,
                    gross_pnl_btc=trade.gross_pnl_btc,
                    fees_usd=trade.fees_usd,
                    fees_btc=trade.fees_btc,
                    fees_source=trade.fees_source,
                    taken_over_at=trade.taken_over_at,  # PRD E9: still the bot's trade
                )
            )
        return sorted(out, key=lambda t: t.closed_at), sorted(test, key=lambda t: t.closed_at)

    def _fees_today(self, account: AccountData | None, now: datetime) -> FeesToday | None:
        """The trades closed since 00:00 UTC, net, against the account's change since then: the
        remainder is "funding & other" (#215). None without a journal."""
        if self.journal is None:
            return None
        start = midnight(now.astimezone(UTC).date())
        today = [
            t
            for t in self.journal.trades(start.date(), start.date())
            if t.status == "closed"
            and t.mode != TEST_MODE
            and t.last_fill is not None
            and start <= t.last_fill <= now
        ]
        account_usd = None if account is None else account.day_pnl
        account_btc = None if account is None else account.day_pnl_btc
        net_usd = _sum([t.pnl_usd for t in today], 2)
        net_btc = _sum([t.pnl_btc for t in today], 8)
        return FeesToday(
            trades=len(today),
            gross_usd=_sum([t.gross_pnl_usd for t in today], 2),
            gross_btc=_sum([t.gross_pnl_btc for t in today], 8),
            fees_usd=_sum([t.fees_usd for t in today], 2),
            fees_btc=_sum([t.fees_btc for t in today], 8),
            net_usd=net_usd,
            net_btc=net_btc,
            account_usd=account_usd,
            account_btc=account_btc,
            other_usd=_less(account_usd, net_usd, 2),
            other_btc=_less(account_btc, net_btc, 8),
            fees_source=_source(today),
        )


def _sum(values: Sequence[float | None], digits: int) -> float | None:
    """The sum, rounded; None when one is not known (0 for none at all)."""
    if any(v is None for v in values):
        return None
    return round(sum(v for v in values if v is not None), digits)


def _less(total: float | None, part: float | None, digits: int) -> float | None:
    return None if total is None or part is None else round(total - part, digits)


def _source(trades: Sequence[JournalTradeData]) -> FeeSource | None:
    """Where the trades' fees came from: all the exchange's, all estimated, or some of each."""
    sources = {t.fees_source for t in trades if t.fees_source is not None}
    if not sources:
        return None
    return sources.pop() if len(sources) == 1 else "mixed"


def _edge(snapshots: list[EquitySnapshot], first: bool) -> EquitySnapshot | None:
    if not snapshots:
        return None
    return snapshots[0] if first else snapshots[-1]


def _from_snapshot(snapshot: EquitySnapshot) -> _Equity:
    return _Equity(
        snapshot.time,
        snapshot.equity_coin,
        snapshot.equity_usd,
        snapshot.balance_coin,
        "snapshot",
        snapshot.open_pnl_coin or 0.0,
        snapshot.open_pnl_usd or 0.0,
    )


def _reading(snapshot: EquitySnapshot) -> AccountReading:
    """The latest snapshot as the account reading the books measure the day and week with."""
    return AccountReading(
        as_of=snapshot.time,
        currency=snapshot.currency,
        balance_coin=snapshot.equity_coin,
        balance_usd=snapshot.equity_usd,
        open_pnl_usd=snapshot.open_pnl_usd,
        open_pnl_coin=snapshot.open_pnl_coin,
        index_usd=snapshot.index_usd,
    )


def _share(pnl: float | None, limit: float | None, gain: bool) -> float | None:
    """The share of a limit a P&L has reached: a gain of the target, a loss of the drawdown."""
    if pnl is None or not limit or (pnl > 0) != gain or pnl == 0:
        return None
    return round(pnl / limit * 100, 1)


def _day_progress(account: AccountData | None, config: ConstitutionConfig) -> LimitProgress:
    """Today against the books' limits, in BTC (#168); USD as a reference."""
    a = account
    return LimitProgress(
        pnl_usd=None if a is None else a.day_pnl,
        pnl_b_pct=None if a is None else a.day_pnl_pct,
        target_pct=config.daily_target_pct * 100,
        drawdown_pct=config.daily_drawdown_pct * 100,
        target_usd=None if a is None else a.day_target_usd,
        drawdown_usd=None if a is None else a.day_limit_usd,
        to_target_usd=None if a is None else a.to_day_target,
        to_drawdown_usd=None if a is None else a.to_day_limit,
        of_target_pct=None if a is None else _share(a.day_pnl_btc, a.day_target_btc, True),
        of_drawdown_pct=None if a is None else _share(a.day_pnl_btc, a.day_limit_btc, False),
        limit_reached=None if a is None else a.day_limit_reached,
        pnl_btc=None if a is None else a.day_pnl_btc,
        target_btc=None if a is None else a.day_target_btc,
        drawdown_btc=None if a is None else a.day_limit_btc,
        to_target_btc=None if a is None else a.to_day_target_btc,
        to_drawdown_btc=None if a is None else a.to_day_limit_btc,
    )


def _week_progress(account: AccountData | None, config: ConstitutionConfig) -> LimitProgress:
    """This week against the books' limits, in BTC (#168); USD as a reference."""
    a = account
    reached = None
    if a is not None and a.week_pnl_btc is not None and a.week_limit_btc is not None:
        reached = a.week_pnl_btc <= a.week_limit_btc
    return LimitProgress(
        pnl_usd=None if a is None else a.week_pnl,
        pnl_b_pct=None if a is None else a.week_pnl_pct,
        target_pct=config.weekly_goal_pct * 100,
        drawdown_pct=config.weekly_drawdown_pct * 100,
        target_usd=None if a is None else a.week_goal_usd,
        drawdown_usd=None if a is None else a.week_limit_usd,
        to_target_usd=None if a is None else a.to_week_goal,
        to_drawdown_usd=None if a is None else a.to_week_limit,
        of_target_pct=None if a is None else _share(a.week_pnl_btc, a.week_goal_btc, True),
        of_drawdown_pct=None if a is None else _share(a.week_pnl_btc, a.week_limit_btc, False),
        limit_reached=reached,
        pnl_btc=None if a is None else a.week_pnl_btc,
        target_btc=None if a is None else a.week_goal_btc,
        drawdown_btc=None if a is None else a.week_limit_btc,
        to_target_btc=None if a is None else a.to_week_goal_btc,
        to_drawdown_btc=None if a is None else a.to_week_limit_btc,
    )
