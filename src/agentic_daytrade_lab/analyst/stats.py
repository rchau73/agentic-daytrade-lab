"""The statistics of a period (#180): pure Python, no model. Everything the narrative may say.

Per source (live, shadow), for all the trades and by setup, session, gamma regime and weekday
or weekend: the count, the wins and losses (a result above or below 0 BTC), the win rate, the
expectancy (the mean result, net of fees since #215) in R, BTC and % of the day's B, the totals,
the mean win and loss, MAE and MFE where journaled, what the stops cost, what the runners earned
and the fees paid. Then the same
figures for all the trades against the previous period of the same length, and the books.

Rounding, once, here: R to 3 decimals, BTC to 8, % of B to 3, the win rate to 1. The number
check (`narrative.check_numbers`) compares the narrative with these rounded values.
"""

from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean

from agentic_daytrade_lab.analyst.studies import read_studies
from agentic_daytrade_lab.analyst.trades import SESSIONS, ClosedTrade, read_trades
from agentic_daytrade_lab.monitor.books import BooksStore, book_index
from agentic_daytrade_lab.monitor.schema import (
    AnalystBooks,
    AnalystChange,
    AnalystGroup,
    AnalystPeriod,
    AnalystStatistics,
    AnalystTables,
    AnalystTrade,
    TradeSource,
)
from agentic_daytrade_lab.trading.constitution import b_in_btc

R_DIGITS, BTC_DIGITS, PCT_DIGITS, RATE_DIGITS = 3, 8, 3, 1
SETUP_ORDER = ("wall range", "continuation", "defended level")
REGIME_ORDER = ("positive", "negative", "neutral", "unknown")
DAY_TYPES = ("weekday", "weekend")
SOURCES: tuple[TradeSource, ...] = ("live", "shadow")
CHANGE_METRICS = ("count", "win_rate_pct", "expectancy_r", "expectancy_btc", "total_btc")


def period_days(period: AnalystPeriod, last: date) -> tuple[date, date]:
    """The period's first and last UTC day: the day itself, or the 7 days ending on it."""
    return (last, last) if period == "day" else (last - timedelta(days=6), last)


def statistics(
    asset: str,
    period: AnalystPeriod,
    last: date,
    journal_root: Path,
    books: BooksStore | None = None,
    studies_dir: Path | None = None,
) -> AnalystStatistics:
    """The period's statistics, from the journal (read only), the books and the studies."""
    first, last = period_days(period, last)
    span = (last - first).days + 1
    previous_last = first - timedelta(days=1)
    previous_first = previous_last - timedelta(days=span - 1)
    trades = read_trades(journal_root, asset, first, last)
    before = read_trades(journal_root, asset, previous_first, previous_last)
    missing: list[str] = []
    b_of = _b_by_day(books, asset, first - timedelta(days=7), last, missing)
    b_pct = {id(t): _b_pct(t, b_of) for t in [*trades, *before]}

    def tables(source: TradeSource, of: list[ClosedTrade]) -> AnalystTables:
        mine = [t for t in of if t.source == source]
        return AnalystTables(
            source=source,
            all=group("all", mine, b_pct),
            by_setup=_by(mine, lambda t: t.setup, SETUP_ORDER, b_pct),
            by_session=_by(mine, lambda t: t.session, SESSIONS, b_pct),
            by_regime=_by(mine, lambda t: t.regime, REGIME_ORDER, b_pct),
            by_day_type=_by(mine, lambda t: t.day_type, DAY_TYPES, b_pct),
        )

    live, shadow = tables("live", trades), tables("shadow", trades)
    previous = {s: group("all", [t for t in before if t.source == s], b_pct) for s in SOURCES}
    current = {"live": live.all, "shadow": shadow.all}
    changes = [
        _change(source, metric, current[source], previous[source])
        for source in SOURCES
        for metric in CHANGE_METRICS
    ]
    studies, unread = read_studies(studies_dir) if studies_dir is not None else ([], [])
    missing.extend(unread)
    if not trades:
        missing.append(f"no closed trade from {first} to {last}")
    return AnalystStatistics(
        asset=asset,
        period=period,
        first_day=first.isoformat(),
        last_day=last.isoformat(),
        previous_first_day=previous_first.isoformat(),
        previous_last_day=previous_last.isoformat(),
        live=live,
        shadow=shadow,
        changes=changes,
        books=_books(trades, b_of, first, last),
        trades=[_trade_row(t, b_pct[id(t)]) for t in trades],
        studies=studies,
        missing=missing,
    )


def group(key: str, trades: list[ClosedTrade], b_pct: dict[int, float | None]) -> AnalystGroup:
    """One row: the figures of these trades."""
    wins = [t for t in trades if t.pnl_btc > 0]
    losses = [t for t in trades if t.pnl_btc < 0]
    rs = [t.r for t in trades if t.r is not None]
    excursions = [t for t in trades if t.mae_r is not None or t.mfe_r is not None]
    pcts = [p for t in trades if (p := b_pct.get(id(t))) is not None]
    return AnalystGroup(
        key=key,
        count=len(trades),
        wins=len(wins),
        losses=len(losses),
        win_rate_pct=_round(len(wins) / len(trades) * 100, RATE_DIGITS) if trades else None,
        expectancy_r=_mean(rs, R_DIGITS),
        expectancy_btc=_mean([t.pnl_btc for t in trades], BTC_DIGITS),
        expectancy_b_pct=_mean(pcts, PCT_DIGITS),
        total_r=_round(sum(rs), R_DIGITS) if rs else None,
        total_btc=round(sum(t.pnl_btc for t in trades), BTC_DIGITS),
        avg_win_r=_mean([t.r for t in wins if t.r is not None], R_DIGITS),
        avg_loss_r=_mean([t.r for t in losses if t.r is not None], R_DIGITS),
        avg_win_btc=_mean([t.pnl_btc for t in wins], BTC_DIGITS),
        avg_loss_btc=_mean([t.pnl_btc for t in losses], BTC_DIGITS),
        mae_r=_mean([t.mae_r for t in excursions if t.mae_r is not None], R_DIGITS),
        mfe_r=_mean([t.mfe_r for t in excursions if t.mfe_r is not None], R_DIGITS),
        excursions=len(excursions),
        stops_btc=round(sum(t.stops_btc for t in trades), BTC_DIGITS),
        stops=sum(t.stops for t in trades),
        runners_btc=round(sum(t.runner_btc for t in trades), BTC_DIGITS),
        runners=sum(1 for t in trades if t.runner),
        fees_btc=round(sum(t.fees_btc for t in trades), BTC_DIGITS),
    )


def _by(
    trades: list[ClosedTrade],
    key: Callable[[ClosedTrade], str],
    order: Iterable[str],
    b_pct: dict[int, float | None],
) -> list[AnalystGroup]:
    """A row per key that has a trade, in the given order, then any other key by name."""
    keys = {key(t) for t in trades}
    ordered = [k for k in order if k in keys] + sorted(keys - set(order))
    return [group(k, [t for t in trades if key(t) == k], b_pct) for k in ordered]


def _change(
    source: TradeSource, metric: str, now: AnalystGroup, before: AnalystGroup
) -> AnalystChange:
    current = _metric(now, metric)
    previous = _metric(before, metric)
    change = None
    if current is not None and previous is not None:
        digits = BTC_DIGITS if "btc" in metric else R_DIGITS
        change = round(current - previous, digits)
    return AnalystChange(
        source=source, metric=metric, current=current, previous=previous, change=change
    )


def _metric(row: AnalystGroup, metric: str) -> float | None:
    value = getattr(row, metric)
    return None if value is None else float(value)


def _b_by_day(
    books: BooksStore | None, asset: str, first: date, last: date, missing: list[str]
) -> dict[date, float]:
    """Each day's B in BTC, from its book (B in USD at the book's index before #168)."""
    if books is None:
        missing.append("no books read: % of B is unknown")
        return {}
    out: dict[date, float] = {}
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        try:
            book = books.read(asset, day)
        except (OSError, ValueError):
            book = None
        if book is None:
            continue
        b_btc = book.b_btc
        if b_btc is None and book.b_usd:
            index = book_index(book)
            b_btc = b_in_btc(book.b_usd, index) if index else None
        if b_btc:
            out[day] = b_btc
    return out


def _b_pct(trade: ClosedTrade, b_of: dict[date, float]) -> float | None:
    """The result in % of its decision day's B (a shadow trade's too: a size, not the books)."""
    b = b_of.get(trade.decided_at.date())
    return None if not b else round(trade.pnl_btc / b * 100, PCT_DIGITS)


def _books(
    trades: list[ClosedTrade], b_of: dict[date, float], first: date, last: date
) -> AnalystBooks:
    days = [b for d, b in b_of.items() if first <= d <= last]
    mean_b = fmean(days) if days else None
    pnl = round(sum(t.pnl_btc for t in trades if t.source == "live"), BTC_DIGITS)
    return AnalystBooks(
        days=len(days),
        b_btc=None if mean_b is None else round(mean_b, BTC_DIGITS),
        live_pnl_btc=pnl,
        live_pnl_b_pct=None if not mean_b else round(pnl / mean_b * 100, PCT_DIGITS),
        live_fees_btc=round(sum(t.fees_btc for t in trades if t.source == "live"), BTC_DIGITS),
    )


def _trade_row(trade: ClosedTrade, b_pct: float | None) -> AnalystTrade:
    return AnalystTrade(
        trade_id=trade.trade_id,
        source=trade.source,  # type: ignore[arg-type]
        setup=trade.setup,
        side=trade.side,  # type: ignore[arg-type]
        session=trade.session,
        regime=trade.regime,
        day_type=trade.day_type,
        decided_at=trade.decided_at,
        closed_at=trade.closed_at,
        pnl_btc=round(trade.pnl_btc, BTC_DIGITS),
        r=None if trade.r is None else round(trade.r, R_DIGITS),
        pnl_b_pct=b_pct,
        exit=trade.exit,
        lines=trade.lines,
        fees_btc=round(trade.fees_btc, BTC_DIGITS),
        taken_over_at=trade.taken_over_at,
    )


def _mean(values: list[float], digits: int) -> float | None:
    return round(fmean(values), digits) if values else None


def _round(value: float, digits: int) -> float:
    return round(value, digits)
