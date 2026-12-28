"""What the bot reads (#109): the recorders' stores, as they are written, never ahead of `now`.

- 30-second and 5-minute candles (`adl-candles record` rewrites the day after every 30 s close,
  closed candles only, so a candle on disk has closed);
- the walls (`adl-walls record`, a row a minute): the newest row computed by `now`;
- the flow (`adl-flow record`): the last 2 minutes of one-second rows, rewritten every second
  (`recent.parquet`), the end of the last row and when the recorder last confirmed it was up
  to date (`latest.json`; C10's age counts from the confirmation, PRD v3.47);
- the books (`adl-books`, at 00:00 UTC): the collateral, the margin band, B and the day's
  limits (#152).

Every read filters on `now`, so a test (or a replay) that writes the future into the stores
still never shows it to a decision.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.monitor.books import BooksStore

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)


class Stores:
    def __init__(self, root: Path, asset: str, instrument: str) -> None:
        self.root = root
        self.asset = asset
        self.instrument = instrument
        self.candles = CandleStore(root)
        self.walls = WallStore(root)
        self.flow = FlowStore(root)
        self.books = BooksStore(root)

    def closed(self, interval: timedelta, start: datetime, now: datetime) -> list[Candle]:
        """The candles that started at or after `start` and closed by `now`, oldest first."""
        read = self.candles.read(self.instrument, interval, start, now)
        return [c for c in read if c.end <= now]

    def last_closed(self, interval: timedelta, now: datetime) -> Candle | None:
        """The newest candle closed by `now` (today's, else yesterday's)."""
        day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        found = self.closed(interval, day - timedelta(days=1), now)
        return found[-1] if found else None

    def walls_at(self, now: datetime) -> WallRow | None:
        """The newest wall row computed by `now`: today's, else yesterday's (just after 00:00)."""
        today = now.astimezone(UTC).date()
        for day in (today, today - timedelta(days=1)):
            rows = [r for r in self.walls.read(self.asset, day) if r.time <= now]
            if rows:
                return rows[-1]
        return None

    def flow_rows(self, now: datetime) -> list[FlowRow]:
        """The recent one-second rows that had closed by `now`, oldest first."""
        return [r for r in self.flow.read_recent(self.instrument) if r.end <= now]

    def flow_end(self) -> datetime | None:
        """When the newest flow row ended (`latest.json`): a new row is a new flow second."""
        return health.flow_last_end(self.root, self.instrument)

    def flow_confirmed(self) -> datetime | None:
        """When the flow recorder last confirmed it was up to date (`latest.json`): C10's flow
        age is `now` minus it (PRD v3.47); the row's end for a file from before v3.47."""
        return health.flow_confirmed(self.root, self.instrument)
