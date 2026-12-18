"""The owner's switch (#109): a flag file the bot reads on every tick.

`scripts/deploy.sh stop-bot` writes `pause`: the bot cancels its resting entry orders, places
no new entry (the constitution refuses it, C11), and keeps managing the open position: its
stops stay on the exchange, its exits and break-even moves go on. `stop-bot --flatten` writes
`flatten`: the constitution's full kill switch (C11: cancel, flatten, stay idle). `start-bot`
removes the file. The file lives in the bot's own volume, so it survives a restart: a bot
stopped by the owner stays stopped until the owner starts it.

Layout: `<root>/control/<ASSET>/stop` holding `pause` or `flatten`.
"""

import os
from pathlib import Path
from typing import Literal

Mode = Literal["pause", "flatten"]
MODES: tuple[Mode, ...] = ("pause", "flatten")


class Control:
    def __init__(self, root: Path, asset: str) -> None:
        self.path = root / "control" / asset / "stop"

    def read(self) -> Mode | None:
        """The owner's stop, or None to trade. Anything unreadable counts as `pause`."""
        try:
            text = self.path.read_text().strip()
        except FileNotFoundError:
            return None
        except OSError:
            return "pause"
        return text if text in MODES else "pause"

    def stop(self, mode: Mode = "pause") -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(mode + "\n")
        os.replace(tmp, self.path)

    def start(self) -> None:
        self.path.unlink(missing_ok=True)
