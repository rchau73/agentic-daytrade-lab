"""A live Nautilus data client that delivers the walls, once a minute, as `WallData`.

It is the live twin of the backtest's recorded walls: both reach the strategy through the same
`subscribe_data(DataType(WallData), client_id=WALLS)`, so the strategy cannot tell them apart.
The walls are computed by the lab's own `snapshot` (E1), unchanged; the blocking fetch runs in a
thread so the event loop keeps serving trades while the chain downloads (about 0.3 s).
"""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from nautilus_trader.cache.cache import Cache
from nautilus_trader.common.component import LiveClock, MessageBus
from nautilus_trader.config import LiveDataClientConfig
from nautilus_trader.data.messages import SubscribeData, UnsubscribeData
from nautilus_trader.live.data_client import LiveDataClient
from nautilus_trader.live.factories import LiveDataClientFactory

from agentic_daytrade_lab.data.walls import snapshot
from agentic_daytrade_lab.data.zero_dte import http_get
from spikes.nautilus.model import WALLS_CLIENT, custom, wall_data


class WallsClientConfig(LiveDataClientConfig, frozen=True):
    asset: str = "BTC"


class WallsDataClient(LiveDataClient):
    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        config: WallsClientConfig,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
    ) -> None:
        super().__init__(
            loop=loop,
            client_id=WALLS_CLIENT,
            venue=None,
            msgbus=msgbus,
            cache=cache,
            clock=clock,
            config=config,
        )
        self._asset = config.asset
        self._task: asyncio.Task[None] | None = None

    async def _connect(self) -> None:
        self._log.info(f"walls for {self._asset} from Deribit mainnet (public)")

    async def _disconnect(self) -> None:
        if self._task is not None:
            self._task.cancel()

    async def _subscribe(self, command: SubscribeData) -> None:
        if self._task is None:
            self._task = self._loop.create_task(self._every_minute())

    async def _unsubscribe(self, command: UnsubscribeData) -> None:
        await self._disconnect()

    async def _every_minute(self) -> None:
        """The current minute's walls now, then one row at the top of every minute."""
        while True:
            now = datetime.now(UTC).replace(second=0, microsecond=0)
            try:
                row = await self._loop.run_in_executor(None, snapshot, self._asset, now, http_get)
                self._handle_data(custom(wall_data(row)))
            except Exception as error:  # a missing minute, not a crash (as the recorder does)
                self._log.warning(f"walls {now:%H:%M}: fetch failed ({error}); next minute")
            wait = now + timedelta(minutes=1) - datetime.now(UTC)
            await asyncio.sleep(max(1.0, wait.total_seconds()))


class WallsClientFactory(LiveDataClientFactory):
    @staticmethod
    def create(  # type: ignore[override]
        loop: asyncio.AbstractEventLoop,
        name: str,
        config: WallsClientConfig,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
        **_: Any,
    ) -> WallsDataClient:
        return WallsDataClient(loop, config, msgbus, cache, clock)
