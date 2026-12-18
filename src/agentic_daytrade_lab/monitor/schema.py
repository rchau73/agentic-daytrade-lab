"""The monitor's messages (ADR 0008): one JSON shape for every stream, version `v`.

    {"v": 1, "type": "candle", "asset": "BTC", "ts": "2026-12-18T14:35:12.250Z", "data": {...}}

These Pydantic models are the source of truth; `frontend/src/schema.ts` is generated from them
(`python -m agentic_daytrade_lab.monitor.schema_ts`) and CI fails when the two drift apart.
Adding a field is not a version bump; removing or renaming one is.

This card (#27) has `candle`, `indicator` and `freshness`; #28-#30 add the others.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

VERSION: Literal[1] = 1

Timeframe = Literal["30s", "5m", "15m", "1h"]
StreamState = Literal["live", "reconnecting", "closed"]
SwingKind = Literal["high", "low"]


def iso_ms(time: datetime) -> str:
    """UTC, ISO 8601, milliseconds, with a Z: the one time format of every message."""
    utc = time.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


UtcTime = Annotated[datetime, PlainSerializer(iso_ms, return_type=str)]
"""A time, sent as `iso_ms` (the TypeScript side sees a string)."""


class _Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )


class CandleData(_Model):
    """One candle; `closed` is false while it is still forming.

    Volumes are in USD, as Deribit counts the inverse perpetual's amounts; `volume_btc` is the
    same volume in the asset's coin (USD / the candle's typical price), for the volume pane.
    """

    tf: Timeframe
    start: UtcTime
    open: float
    high: float
    low: float
    close: float
    volume: float
    buy_volume: float
    sell_volume: float
    volume_btc: float
    closed: bool


class IndicatorData(_Model):
    """The indicators of the candle that starts at `start`, from `data/indicators.py`.

    None during an indicator's warm-up. `delta` is buy minus sell volume in the coin (BTC).
    `swing` is set once the swing is known (two candles after it), so a candle's indicator can
    be sent again with its swing.
    """

    tf: Timeframe
    start: UtcTime
    ema9: float | None
    sma20: float | None
    vwap: float
    vwap_p1: float
    vwap_m1: float
    vwap_p2: float
    vwap_m2: float
    rsi14: float | None
    delta: float
    swing: SwingKind | None


class FreshnessData(_Model):
    """The age in seconds of each feed C10 reads (None: never seen), and the stream's state.

    The browser shows these ages as they are: it never computes an age from its own clock.
    """

    candles_30s: float | None
    walls: float | None
    flow: float | None
    stream: StreamState
    since: UtcTime


class _Envelope(_Model):
    v: Literal[1] = VERSION
    asset: str
    ts: UtcTime


class CandleMessage(_Envelope):
    type: Literal["candle"] = "candle"
    data: CandleData


class IndicatorMessage(_Envelope):
    type: Literal["indicator"] = "indicator"
    data: IndicatorData


class FreshnessMessage(_Envelope):
    type: Literal["freshness"] = "freshness"
    data: FreshnessData


MarketMessage = Annotated[
    CandleMessage | IndicatorMessage | FreshnessMessage, Field(discriminator="type")
]
"""What `WS /ws/market` sends."""


class CandleHistory(_Model):
    """`GET /api/candles`: the window's candles and their indicators, oldest first.

    The last candle may still be forming (`closed` false).
    """

    asset: str
    tf: Timeframe
    candles: list[CandleData]
    indicators: list[IndicatorData]


class Health(_Model):
    """`GET /api/health`: the server answers, and the state of its Deribit stream."""

    asset: str
    stream: StreamState


# The models the TypeScript file declares, in this order.
EXPORTED: tuple[type[BaseModel], ...] = (
    CandleData,
    IndicatorData,
    FreshnessData,
    CandleMessage,
    IndicatorMessage,
    FreshnessMessage,
    CandleHistory,
    Health,
)
