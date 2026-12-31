"""The owner's switch (#109): a flag file the bot reads on every tick.

`scripts/deploy.sh stop-bot` writes `pause`: the bot cancels its resting entry orders, places
no new entry (the constitution refuses it, C11), and keeps managing the open position: its
stops stay on the exchange, its exits and break-even moves go on. `stop-bot --flatten` writes
`flatten`: the constitution's full kill switch (C11: cancel, flatten, stay idle). `start-bot`
removes the file. The file lives in the bot's own volume, so it survives a restart: a bot
stopped by the owner stays stopped until the owner starts it.

Who set it (#373): the monitor's Auto switch writes the same file, and the line after the mode
records who (`by: monitor`, the owner) and when (`at:`, UTC). A pause the owner set stays until
the owner lifts it (the owner, 2026-12-28): `adl-bot start` (deploy.sh start-bot, the PM after a
deploy) refuses it, `start --owner` is the owner's own override, and `adl-bot stop` keeps it the
owner's. A file of the mode alone (before #373) is nobody's: start clears it, as before.

Layout: `<root>/control/<ASSET>/stop` holding `pause` or `flatten`, then `by: …` and `at: …`.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from agentic_daytrade_lab.data import atomic

log = logging.getLogger(__name__)

Mode = Literal["pause", "flatten"]
MODES: tuple[Mode, ...] = ("pause", "flatten")
OWNER = "monitor"
"""The `by` of a switch the owner set from the monitor (monitor/manual.py `BY`)."""
BRT = timezone(timedelta(hours=-3))


@dataclass(frozen=True)
class Stop:
    """The switch as written: its mode, who set it and when (None in a file before #373)."""

    mode: Mode
    by: str | None = None
    at: datetime | None = None

    @property
    def owners_pause(self) -> bool:
        return self.mode == "pause" and self.by == OWNER


class Control:
    def __init__(self, root: Path, asset: str) -> None:
        self.path = root / "control" / asset / "stop"

    def read(self) -> Mode | None:
        """The owner's stop, or None to trade. Anything unreadable counts as `pause`."""
        stop = self.read_stop()
        return stop.mode if stop else None

    def read_stop(self) -> Stop | None:
        """The switch with who set it and when; None to trade. Unreadable counts as `pause`."""
        try:
            return self.read_stop_or_raise()
        except OSError:
            return Stop("pause")

    def read_stop_or_raise(self) -> Stop | None:
        """`read_stop` for a reader that decides itself what an unreadable file means: no file is
        None, any other `OSError` is raised (the guard counts it as not paused)."""
        try:
            lines = self.path.read_text().strip().splitlines()
        except FileNotFoundError:
            return None
        first = lines[0].strip() if lines else ""
        mode: Mode = "flatten" if first == "flatten" else "pause"
        fields = dict(
            (key.strip(), value.strip())
            for key, sep, value in (line.partition(":") for line in lines[1:])
            if sep
        )
        return Stop(mode, fields.get("by") or None, _time(fields.get("at")))

    def stop(self, mode: Mode = "pause", by: str | None = None, at: datetime | None = None) -> None:
        text = mode + "\n"
        if by is not None:
            text += f"by: {by}\n"
        if at is not None:
            text += f"at: {at.astimezone(UTC).isoformat()}\n"
        atomic.write_text(self.path, text)  # the bot reads it every tick (#176)

    def start(self) -> None:
        self.path.unlink(missing_ok=True)


def owners_pause_message(stop: Stop) -> str:
    """What `start-bot` says when it refuses the owner's pause (#373), the time in BRT."""
    when = (
        f" at {stop.at.astimezone(BRT):%H:%M} BRT on {stop.at.astimezone(BRT):%d/%m}"
        if stop.at
        else ""
    )
    return (
        f"Auto stays paused: the owner paused it{when} from the monitor. Only the owner lifts "
        "it: the monitor's Auto switch, or scripts/deploy.sh start-bot --owner"
    )


def _time(text: str | None) -> datetime | None:
    """The `at:` field; an unreadable one is an unknown time (the pause itself still holds)."""
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        log.warning("control: unreadable at: %r", text)
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
