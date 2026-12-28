"""The manual commands' channel (#269): the monitor relays the owner's orders, the bot executes.

**One writer.** Only the bot holds the trading key and the position check, so only the bot sends
orders; the monitor writes a command file and reads the bot's answer. Files, not an HTTP endpoint
in the bot, because:

- the stack already works this way (the stop switch `control/<ASSET>/stop`, the test-mode switch
  in `settings/`): no server, no port and no new network surface in the process that holds the
  key, and nothing else on the stack's network can reach it;
- the volumes are the permission boundary: only the monitor mounts the commands volume writable,
  only the bot writes its answers (in its own volume, which the monitor mounts read only);
- the bot reads the folder every tick (`bot/cli.py`: 0.25 s), so a click reaches the exchange in
  about 0.3 s plus Deribit's answer, within the 1 s target.

**Layout.**

- `<commands-root>/<ASSET>/commands/<id>.json`: one command, written atomically by the monitor
  (`ADL_MANUAL_DIR`, the `manual` volume; default `<journal-root>/manual`).
- `<journal-root>/manual/<ASSET>/results/<id>.json`: the bot's answer to it.
- `<journal-root>/manual/<ASSET>/state.json`: the manual desk as the bot sees it (open orders,
  the position, the manual book, the auto switch, why the controls are disabled), rewritten
  when it changes and at least every `STATE_EVERY`.

**Never replayed.** A command older than `COMMAND_TTL` when the bot reads it is answered
"expired" and never executed (a click from before a restart must not trade later), and a command
with an answer is never executed again. The monitor removes commands older than `KEEP_FOR`.
"""

import logging
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.monitor.schema import (
    TAKEOVER_NOTE_MAX,
    ManualResult,
    ManualStateData,
    TakeoverChange,
    TakeoverReason,
)

log = logging.getLogger(__name__)

MANUAL_DIR_ENV = "ADL_MANUAL_DIR"
COMMAND_TTL = timedelta(seconds=5)
"""A command not read within this is answered "expired", never executed."""
KEEP_FOR = timedelta(minutes=10)
"""How long command and result files are kept."""
STATE_EVERY = timedelta(seconds=1)
"""The state file is rewritten at least this often: its age says the bot is alive."""
STATE_STALE = timedelta(seconds=5)
"""A state older than this: the bot is not running, the controls are disabled."""

CommandKind = Literal["order", "move", "cancel", "flatten", "auto", "takeover", "reason"]


class ManualCommand(BaseModel):
    """One command from the monitor. `side`, `price`, `market` for an order; `order` (a label)
    and `price` for a move; `order` for a cancel; `on` for the auto switch; `reason` and `note`
    for a takeover of the bot trade (PRD E9), and for the `reason` of a later change of it
    (`change`, `order`)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    kind: CommandKind
    at: datetime
    by: str = "monitor"
    side: Literal["buy", "sell"] | None = None
    price: float | None = None
    market: bool = False
    order: str | None = None
    on: bool | None = None
    reason: TakeoverReason | None = None
    note: str | None = Field(default=None, max_length=TAKEOVER_NOTE_MAX)
    change: TakeoverChange | None = None


def commands_root(journal_root: Path) -> Path:
    """Where the commands are: `ADL_MANUAL_DIR`, else `<journal-root>/manual`."""
    configured = os.environ.get(MANUAL_DIR_ENV)
    return Path(configured) if configured else journal_root / "manual"


def new_id() -> str:
    return uuid.uuid4().hex


class Channel:
    """Both ends of the channel for one asset: the monitor writes commands and reads answers and
    the state; the bot reads commands and writes answers and the state."""

    def __init__(self, journal_root: Path, asset: str, commands: Path | None = None) -> None:
        base = commands if commands is not None else commands_root(journal_root)
        self.commands = base / asset / "commands"
        own = journal_root / "manual" / asset
        self.results = own / "results"
        self.state_path = own / "state.json"

    # --- the monitor ---------------------------------------------------------------------------

    def send(self, command: ManualCommand) -> None:
        """Write a command atomically (the bot reads the whole file or none of it)."""
        atomic.write_text(self.commands / f"{command.id}.json", command.model_dump_json())

    def result(self, command_id: str) -> ManualResult | None:
        """The bot's answer, or None while there is none."""
        try:
            text = (self.results / f"{command_id}.json").read_text()
            return ManualResult.model_validate_json(text)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            log.warning("manual: answer %s unreadable: %s", command_id, error)
            return None

    def state(self) -> ManualStateData | None:
        """The bot's last state, or None when it never wrote one (or it cannot be read)."""
        try:
            return ManualStateData.model_validate_json(self.state_path.read_text())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            log.warning("manual: state unreadable: %s", error)
            return None

    def prune(self, now: datetime) -> None:
        """Remove the monitor's commands older than `KEEP_FOR` (its own folder only)."""
        _prune(self.commands, now)

    # --- the bot -------------------------------------------------------------------------------

    def pending(self) -> list[tuple[ManualCommand | None, str]]:
        """The commands with no answer yet, oldest first: (the command, its id), the command None
        when the file is not a command (answered as an error)."""
        try:
            files = sorted(self.commands.glob("*.json"), key=lambda p: p.stat().st_mtime_ns)
        except OSError:
            return []
        out: list[tuple[ManualCommand | None, str]] = []
        for path in files:
            command_id = path.stem
            if (self.results / path.name).exists():
                continue
            try:
                command = ManualCommand.model_validate_json(path.read_text())
            except FileNotFoundError:
                continue
            except (OSError, ValidationError, ValueError) as error:
                log.warning("manual: command %s unreadable: %s", command_id, error)
                out.append((None, command_id))
                continue
            if command.id != command_id:
                out.append((None, command_id))
                continue
            out.append((command, command_id))
        return out

    def answer(self, result: ManualResult) -> None:
        atomic.write_text(self.results / f"{result.id}.json", result.model_dump_json())

    def write_state(self, state: ManualStateData) -> None:
        atomic.write_text(self.state_path, state.model_dump_json())

    def prune_results(self, now: datetime) -> None:
        _prune(self.results, now)


def _prune(folder: Path, now: datetime) -> None:
    cutoff = (now - KEEP_FOR).timestamp()
    try:
        paths = list(folder.glob("*.json"))
    except OSError:
        return
    for path in paths:
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            continue
