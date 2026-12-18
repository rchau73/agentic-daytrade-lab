"""The lab's data in NautilusTrader's types: the instrument, trade ticks and the walls.

The conversions are pure and small on purpose: the spike asks whether Nautilus can carry the
lab's own data (E1) unchanged, so nothing here recomputes a candle or a wall.
"""

import math
from collections.abc import Iterable
from decimal import Decimal

from nautilus_trader.core.data import Data
from nautilus_trader.model.currencies import BTC, USD
from nautilus_trader.model.custom import customdataclass
from nautilus_trader.model.data import BarType, CustomData, DataType, TradeTick
from nautilus_trader.model.enums import AggressorSide
from nautilus_trader.model.identifiers import ClientId, InstrumentId, Symbol, TradeId, Venue
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Price, Quantity

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.walls import WallRow

DERIBIT = Venue("DERIBIT")
BTC_PERPETUAL = InstrumentId(Symbol("BTC-PERPETUAL"), DERIBIT)
"""The id the Deribit adapter gives the instrument live, so backtest and live name it the same."""

BAR_30S = BarType.from_str(f"{BTC_PERPETUAL}-30-SECOND-LAST-INTERNAL")
"""30-second bars Nautilus builds itself from trade ticks (INTERNAL): Deribit has no 30 s bars."""

WALLS_CLIENT = ClientId("WALLS")
"""The data client that delivers the walls: the backtest's recorded rows, or the live fetcher."""

NANOS = 1_000_000_000


def btc_perpetual() -> CryptoPerpetual:
    """Deribit's BTC-PERPETUAL as `public/get_instrument` describes it (2026-12-18).

    An inverse contract: the amount is in USD (multiples of 10), margin and P&L are in BTC.
    Tick 0.5 USD; maker 0.015 %, taker 0.035 %.
    """
    return CryptoPerpetual(
        instrument_id=BTC_PERPETUAL,
        raw_symbol=Symbol("BTC-PERPETUAL"),
        base_currency=BTC,
        quote_currency=USD,
        settlement_currency=BTC,
        is_inverse=True,
        price_precision=1,
        price_increment=Price.from_str("0.5"),
        size_precision=0,
        size_increment=Quantity.from_int(10),
        max_quantity=None,
        min_quantity=Quantity.from_int(10),
        max_notional=None,
        min_notional=None,
        max_price=None,
        min_price=None,
        margin_init=Decimal("0.02"),
        margin_maint=Decimal("0.01"),
        maker_fee=Decimal("0.00015"),
        taker_fee=Decimal("0.00035"),
        ts_event=0,
        ts_init=0,
    )


def trade_ticks(
    trades: Iterable[Trade], instrument_id: InstrumentId = BTC_PERPETUAL
) -> list[TradeTick]:
    """Our trades as Nautilus trade ticks, oldest first.

    Block trades and combo legs are dropped, for the same reason `build_candles` keeps them out
    of the price: their price was negotiated off the book. Nautilus would otherwise put them in
    the bar's high or low.
    """
    ticks = []
    for t in sorted(trades, key=lambda t: (t.time, t.seq)):
        if t.off_book:
            continue
        ns = int(t.time.timestamp() * 1000) * 1_000_000  # Deribit stamps trades in ms
        ticks.append(
            TradeTick(
                instrument_id=instrument_id,
                price=Price(t.price, 1),
                size=Quantity(t.amount, 0),
                aggressor_side=AggressorSide.BUYER if t.side is Side.BUY else AggressorSide.SELLER,
                trade_id=TradeId(t.trade_id or str(t.seq)),
                ts_event=ns,
                ts_init=ns,
            )
        )
    return ticks


@customdataclass
class WallData(Data):
    """One minute's walls (`WallRow`, E1) as Nautilus custom data that a strategy subscribes to.

    Nautilus custom data fields must be plain values, so a missing level (no chain, no flip) is
    NaN here instead of None, and `regime`/`reason` are "" instead of None.
    """

    asset: str = ""
    spot: float = math.nan
    call_wall: float = math.nan
    put_wall: float = math.nan
    call_low: float = math.nan
    call_high: float = math.nan
    put_low: float = math.nan
    put_high: float = math.nan
    flip: float = math.nan
    regime: str = ""
    reason: str = ""

    @property
    def has_walls(self) -> bool:
        return not (math.isnan(self.put_low) or math.isnan(self.call_high))


def wall_data(row: WallRow) -> WallData:
    """A `WallRow` as `WallData`, stamped at the minute it describes (what was known then)."""
    ns = int(row.time.timestamp()) * NANOS

    def num(value: float | None) -> float:
        return math.nan if value is None else value

    return WallData(
        ts_event=ns,
        ts_init=ns,
        asset=row.asset,
        spot=num(row.spot),
        call_wall=num(row.call_wall),
        put_wall=num(row.put_wall),
        call_low=num(row.call_low),
        call_high=num(row.call_high),
        put_low=num(row.put_low),
        put_high=num(row.put_high),
        flip=num(row.flip),
        regime=row.regime or "",
        reason=row.reason or "",
    )


def custom(data: WallData) -> CustomData:
    """Wrapped for the data engine, which routes only its own types and `CustomData`."""
    return CustomData(DataType(WallData), data)
