"""The owner's pause survives the PM's start-bot (#373, the owner 2026-12-28: a pause the owner
sets stays until the owner lifts it).

The monitor's Auto switch and `deploy.sh stop-bot`/`start-bot` share one control file
(`bot/control.py`); it records who set it. `adl-bot start` (what `start-bot` runs) refuses the
owner's pause, `start --owner` is the owner's own override, the PM's pause and the kill switch
clear as before. `tests/test_deploy.py` covers the script around it.
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_daytrade_lab.bot import cli
from agentic_daytrade_lab.bot.control import OWNER, Control, Stop, owners_pause_message
from tests.test_bot import run
from tests.test_manual import NOW, command, started

AT = datetime(2026, 12, 18, 12, 12, tzinfo=UTC)  # 09:12 BRT


def test_the_file_records_who_and_when_and_reads_the_old_form(tmp_path: Path) -> None:
    control = Control(tmp_path, "BTC")
    control.stop("pause", by=OWNER, at=AT)
    assert control.read() == "pause"
    assert control.read_stop() == Stop("pause", OWNER, AT)
    control.path.write_text("flatten\n")  # written before #373: the mode alone, nobody's
    assert control.read() == "flatten" and control.read_stop() == Stop("flatten")
    control.path.write_text("garbage\n")  # unreadable still counts as a pause
    assert control.read_stop() == Stop("pause")
    control.start()
    assert control.read() is None and control.read_stop() is None


def test_the_owners_auto_off_is_the_owners_pause(tmp_path: Path) -> None:
    async def scenario() -> None:
        world, bot = await started(tmp_path)
        off = await bot.manual.execute(command("auto", on=False), NOW)
        assert off.ok, off.reason
        stop = Control(tmp_path, "BTC").read_stop()
        assert stop == Stop("pause", OWNER, NOW) and stop.owners_pause
        await world.client.close()  # type: ignore[union-attr]

    run(scenario)


def test_start_refuses_the_owners_pause(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Given the owner paused Auto from the monitor, when the PM runs start-bot, then it exits 1,
    Auto stays paused, and the message names the owner's pause and its time in BRT."""
    control = Control(tmp_path, "BTC")
    control.stop("pause", by=OWNER, at=AT)
    assert cli.start(control, "BTC", owner=False) == 1
    err = capsys.readouterr().err
    assert "Auto stays paused: the owner paused it at 09:12 BRT on 18/12 from the monitor" in err
    assert "start-bot --owner" in err
    assert control.read_stop() == Stop("pause", OWNER, AT)


def test_start_owner_lifts_the_owners_pause(tmp_path: Path) -> None:
    control = Control(tmp_path, "BTC")
    control.stop("pause", by=OWNER, at=AT)
    assert cli.start(control, "BTC", owner=True) == 0
    assert control.read() is None


def test_the_pms_pause_is_cleared_by_start_as_before(tmp_path: Path) -> None:
    control = Control(tmp_path, "BTC")
    assert cli.stop(control, "BTC", "pause", AT) == 0
    stop = control.read_stop()
    assert stop is not None and stop.mode == "pause" and not stop.owners_pause
    assert cli.start(control, "BTC", owner=False) == 0
    assert control.read() is None
    control.path.parent.mkdir(parents=True, exist_ok=True)
    control.path.write_text("pause\n")  # a pause written before #373 is nobody's
    assert cli.start(control, "BTC", owner=False) == 0 and control.read() is None


def test_the_pms_stop_keeps_the_owners_pause_the_owners(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The PM pauses before a deploy: over the owner's pause it changes nothing, so the PM's
    start-bot after the deploy still refuses."""
    control = Control(tmp_path, "BTC")
    control.stop("pause", by=OWNER, at=AT)
    assert cli.stop(control, "BTC", "pause", NOW) == 0
    assert "already paused by the owner" in capsys.readouterr().out
    assert control.read_stop() == Stop("pause", OWNER, AT)
    assert cli.start(control, "BTC", owner=False) == 1


def test_the_kill_switch_is_unchanged(tmp_path: Path) -> None:
    """`stop-bot --flatten` replaces any pause; only start-bot clears it, as before."""
    control = Control(tmp_path, "BTC")
    control.stop("pause", by=OWNER, at=AT)
    assert cli.stop(control, "BTC", "flatten", NOW) == 0
    assert control.read() == "flatten"
    assert cli.start(control, "BTC", owner=False) == 0
    assert control.read() is None


def test_the_cli_parses_start_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # no .env
    monkeypatch.setenv("ADL_ASSET", "BTC")
    control = Control(tmp_path, "BTC")
    control.stop("pause", by=OWNER, at=AT)
    argv = ["--root", str(tmp_path), "--journal-root", str(tmp_path), "start"]
    assert cli.main(argv) == 1 and control.read() == "pause"
    assert cli.main([*argv, "--owner"]) == 0 and control.read() is None


def test_the_message_without_a_time() -> None:
    message = owners_pause_message(Stop("pause", OWNER))
    assert message.startswith("Auto stays paused: the owner paused it from the monitor.")


def test_the_cli_stop_writes_the_pms_pause(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ADL_ASSET", "BTC")
    argv = ["--root", str(tmp_path), "--journal-root", str(tmp_path), "stop"]
    assert cli.main(argv) == 0
    stop = Control(tmp_path, "BTC").read_stop()
    assert stop is not None and stop.mode == "pause" and stop.by == cli.SWITCH_BY
    assert cli.main([*argv, "--flatten"]) == 0
    assert Control(tmp_path, "BTC").read() == "flatten"
