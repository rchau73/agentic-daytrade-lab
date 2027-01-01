"""scripts/bench-night.sh (#124): the benchmark only at night, at low priority, paused when busy.

A fake `date` (the UTC hour from a file), guard (its answer from a file), `adl-bench` (ticks into
a file until stopped), `ollama` and `launchctl` on PATH: nothing real runs, nothing is installed.
"""

import contextlib
import os
import plistlib
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "bench-night.sh"
DEFAULT_ISSUES = (53, 57, 56, 79, 99, 84, 50, 25, 72, 60)
PLIST = ROOT / "scripts" / "launchd" / "com.github.rchau73.adl-bench-night.plist"

FAKES = {
    "date": """#!/usr/bin/env bash
if [ "$*" = "-u +%H" ]; then cat "$FAKE_HOUR"; else /bin/date "$@"; fi
""",
    "fake-guard": """#!/usr/bin/env bash
echo called >> "$GUARD_CALLS"
code="$(cat "$FAKE_GUARD")"
if [ "$code" = 0 ]; then echo "quiet: no open trade"; else
  echo "busy: price 42,600.0 within one range width of the put range"; fi
exit "$code"
""",
    "adl-bench": """#!/usr/bin/env bash
echo "$*" > "$BENCH_ARGS"
echo "$$" > "$BENCH_PID"
n=0
while [ "$n" -lt "${BENCH_TICKS_MAX:-100000}" ]; do
  echo t >> "$BENCH_TICKS"; n=$((n + 1)); sleep 0.05
done
""",
    "ollama": """#!/usr/bin/env bash
echo "ollama $*" >> "$OLLAMA_CALLS"
if [ "$1" = ps ]; then printf 'NAME ID SIZE\\nqwen2.5-coder:7b abc 5GB\\n'; fi
""",
    "launchctl": """#!/usr/bin/env bash
echo "launchctl $*" >> "$LAUNCHCTL_CALLS"
""",
}


@dataclass
class Night:
    tmp: Path
    env: dict[str, str]

    def file(self, name: str) -> Path:
        return self.tmp / name

    def set(self, name: str, value: str) -> None:
        self.file(name).write_text(value)

    def lines(self, name: str) -> list[str]:
        path = self.file(name)
        return path.read_text().splitlines() if path.exists() else []

    def ticks(self) -> int:
        return len(self.lines("ticks"))

    def start(self, *args: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            ["bash", str(SCRIPT), *args],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def run(self, *args: str) -> tuple[int, str]:
        done = subprocess.run(
            ["bash", str(SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return done.returncode, done.stdout + done.stderr


@pytest.fixture
def night(tmp_path: Path) -> Iterator[Night]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in FAKES.items():
        path = bin_dir / name
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    base = {k: v for k, v in os.environ.items() if not k.startswith("ADL_")}
    env = {
        **base,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path / "home"),
        "FAKE_HOUR": str(tmp_path / "hour"),
        "FAKE_GUARD": str(tmp_path / "guard"),
        "GUARD_CALLS": str(tmp_path / "guard_calls"),
        "BENCH_ARGS": str(tmp_path / "bench_args"),
        "BENCH_PID": str(tmp_path / "bench_pid"),
        "BENCH_TICKS": str(tmp_path / "ticks"),
        "OLLAMA_CALLS": str(tmp_path / "ollama_calls"),
        "LAUNCHCTL_CALLS": str(tmp_path / "launchctl_calls"),
        "ADL_GUARD_CMD": "fake-guard",
        "ADL_BENCH_CMD": "adl-bench",
        "ADL_BENCH_OUT": str(tmp_path / "out"),
        "ADL_BENCH_CONFIG": str(tmp_path / "night.conf"),
        "ADL_BENCH_EVERY": "0.1",
    }
    n = Night(tmp_path, env)
    n.set("hour", "05\n")  # 02:00 BRT
    n.set("guard", "0")
    yield n
    pid_file = tmp_path / "bench_pid"
    if pid_file.exists():  # never leave a fake bench behind, even when a test fails
        with contextlib.suppress(ProcessLookupError, PermissionError, ValueError):
            os.killpg(int(pid_file.read_text()), signal.SIGKILL)


def until(condition: Callable[[], bool], timeout: float = 10.0) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def finish(proc: subprocess.Popen[str]) -> str:
    try:
        out, _ = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
    return out


def test_the_script_is_valid_bash_and_executable() -> None:
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0
    assert os.access(SCRIPT, os.X_OK)


def test_the_benchmark_sleeps_by_day(night: Night) -> None:
    """Given 10:00 BRT (13:00 UTC), then bench-night.sh does nothing."""
    night.set("hour", "13\n")
    code, out = night.run("run")
    assert code == 0 and "outside 01:00-06:00 BRT: nothing to do" in out
    assert night.lines("bench_args") == [] and night.lines("guard_calls") == []


@pytest.mark.parametrize(("hour", "inside"), [("03", False), ("04", True), ("08", True)])
def test_the_window_is_04_to_09_utc(night: Night, hour: str, inside: bool) -> None:
    night.set("hour", hour + "\n")
    env = {**night.env, "BENCH_TICKS_MAX": "1"}
    done = subprocess.run(
        ["bash", str(SCRIPT), "run"], env=env, capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0
    assert bool(night.lines("bench_args")) is inside


def test_the_benchmark_pauses_at_a_wall(night: Night) -> None:
    """Given 02:00 BRT and the price comes within one range width of the put range, then the
    benchmark is paused until the guard is quiet; at 06:00 BRT it stops, Ollama is unloaded."""
    proc = night.start("run")
    try:
        until(lambda: night.ticks() > 3)
        pid = int(night.file("bench_pid").read_text())
        assert os.getpgid(pid) == pid  # its own process group, paused and stopped as one

        night.set("guard", "1")  # the price nears the put range
        time.sleep(0.6)
        paused_at = night.ticks()
        time.sleep(0.6)
        assert night.ticks() == paused_at  # paused: not one tick

        night.set("guard", "0")  # quiet again
        until(lambda: night.ticks() > paused_at + 3)

        night.set("hour", "09\n")  # 06:00 BRT
        out = finish(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, out
    assert "guard busy: bench paused: busy: price 42,600.0 within one range width" in out
    assert "guard quiet: bench continued" in out
    assert "06:00 BRT: stopping the bench" in out
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert "ollama stop qwen2.5-coder:7b" in night.lines("ollama_calls")


MAX_NICE = 20 if sys.platform == "darwin" else 19


def test_it_runs_under_nice_19_and_resumes_with_skip_done(night: Night) -> None:
    """The defaults: the ten issues and the two options, --skip-done so the next night resumes
    from runs.jsonl; the bench runs at the lowest priority."""
    proc = night.start("run")
    try:
        until(lambda: night.file("bench_pid").exists() and night.ticks() > 0)
        pid = night.file("bench_pid").read_text().strip()
        nice = subprocess.run(["ps", "-o", "nice=", "-p", pid], capture_output=True, text=True)
        night.set("hour", "09\n")
        finish(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
    # 19 above this process: under an outer `nice -n 19` (AGENTS.md: the checks on the owner's
    # machine, and the AI SDLC agents running them) that is 38, capped at the system's maximum
    # (20 on macOS, 19 on Linux). Plain runs and CI still expect exactly 19.
    assert int(nice.stdout) == min(os.nice(0) + 19, MAX_NICE)
    issues = " ".join(f"--issue {n}" for n in DEFAULT_ISSUES)
    assert night.lines("bench_args") == [
        f"--skip-done --out {night.file('out')} {issues} "
        "--option aider-gemini --option aider-ollama"
    ]


def test_busy_at_the_start_waits_before_starting(night: Night) -> None:
    night.set("guard", "1")
    proc = night.start("run")
    try:
        until(lambda: len(night.lines("guard_calls")) >= 3)
        assert not night.file("bench_args").exists()
        night.set("hour", "09\n")
        out = finish(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert "guard busy: not starting yet" in out
    assert not night.file("bench_args").exists()


def test_a_bench_that_ends_ends_the_night(night: Night) -> None:
    env = {**night.env, "BENCH_TICKS_MAX": "2", "ADL_BENCH_OPTIONS": "aider-gemini"}
    done = subprocess.run(
        ["bash", str(SCRIPT), "run"], env=env, capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0 and "the bench ended (exit 0)" in done.stdout
    assert night.lines("ollama_calls") == []  # no Ollama option: nothing to unload
    assert not (night.file("out") / "night.lock").exists()


def test_the_issues_and_options_come_from_the_config_file(night: Night) -> None:
    night.set("night.conf", 'ISSUES="20 22"\nOPTIONS="aider-gemini"\n')
    env = {**night.env, "BENCH_TICKS_MAX": "1"}
    subprocess.run(["bash", str(SCRIPT), "run"], env=env, capture_output=True, timeout=30)
    args = night.lines("bench_args")[0]
    assert args.endswith("--issue 20 --issue 22 --option aider-gemini")
    env["ADL_BENCH_ISSUES"] = "99"  # the environment wins
    subprocess.run(["bash", str(SCRIPT), "run"], env=env, capture_output=True, timeout=30)
    assert night.lines("bench_args")[0].endswith("--issue 99 --option aider-gemini")


def test_the_guides_come_from_the_config_file(night: Night) -> None:
    night.set("night.conf", 'ISSUES="20"\nOPTIONS="aider-gemini-lite"\nGUIDES="agents none"\n')
    env = {**night.env, "BENCH_TICKS_MAX": "1"}
    subprocess.run(["bash", str(SCRIPT), "run"], env=env, capture_output=True, timeout=30)
    args = night.lines("bench_args")[0]
    assert args.endswith("--issue 20 --option aider-gemini-lite --guides agents --guides none")


def test_one_run_at_a_time(night: Night) -> None:
    (night.file("out") / "night.lock").mkdir(parents=True)
    code, out = night.run("run")
    assert code == 0 and "another run holds" in out
    assert night.lines("bench_args") == []


def test_install_and_uninstall_a_launchd_user_agent(night: Night) -> None:
    """Into $HOME/Library/LaunchAgents (a temporary HOME here), with this repo's path."""
    code, out = night.run("install")
    assert code == 0, out
    target = night.tmp / "home" / "Library" / "LaunchAgents" / PLIST.name
    agent = plistlib.loads(target.read_bytes())
    assert agent["ProgramArguments"] == ["/bin/bash", f"{ROOT}/scripts/bench-night.sh", "run"]
    assert agent["StartCalendarInterval"] == {"Minute": 0}
    assert "__" not in target.read_text()
    assert any("bootstrap" in c for c in night.lines("launchctl_calls"))
    code, _ = night.run("uninstall")
    assert code == 0 and not target.exists()


def test_the_plist_template_is_valid() -> None:
    agent = plistlib.loads(PLIST.read_bytes())
    assert agent["Label"] == "com.github.rchau73.adl-bench-night"
    assert agent["Nice"] == 19


def test_bad_arguments_exit_2(night: Night) -> None:
    assert night.run("now")[0] == 2
    assert night.run()[0] == 2
