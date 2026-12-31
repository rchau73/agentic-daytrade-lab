"""The deployment (#35): health checks, the image's contents, compose and scripts/deploy.sh.

What needs a running Docker daemon is skipped without one: `docker compose config` and, when
ADL_TEST_IMAGE names a built image, what is inside the image. The rest runs everywhere.
"""

import asyncio
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Candle, Side, Trade, build_candles
from agentic_daytrade_lab.data.cli import main, record, walls_main
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, WallStore
from agentic_daytrade_lab.data.walls import snapshot

ROOT = Path(__file__).parent.parent
DEPLOY = ROOT / "scripts" / "deploy.sh"
FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
NOW = datetime(2026, 12, 18, 12, 0, 40, tzinfo=UTC)
THIRTY_S = timedelta(seconds=30)
# GROQ_API_KEY stays though Groq is gone (ADR 0011): an old .env may still hold the key.
SECRET_NAMES = ("GROQ_API_KEY", "GOOGLE_API_KEY", "GITHUB_TOKEN", "GH_TOKEN")


def candle(start: datetime) -> Candle:
    return Candle(start, THIRTY_S, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1, 0.0)


# --- the health checks: read what the recorders already write -------------------------------


def test_a_fresh_candle_is_healthy_and_a_stale_one_is_not(tmp_path: Path) -> None:
    CandleStore(tmp_path).write("BTC-PERPETUAL", [candle(NOW.replace(second=0) - THIRTY_S)])
    assert health.candles_last_end(tmp_path, "BTC-PERPETUAL", NOW) == NOW.replace(second=0)
    assert health.check("candles", tmp_path, "BTC-PERPETUAL", NOW) == 0
    assert health.check("candles", tmp_path, "BTC-PERPETUAL", NOW + timedelta(minutes=2)) == 1


def test_no_candle_is_unhealthy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert health.check("candles", tmp_path, "BTC-PERPETUAL", NOW) == 1
    assert "never recorded" in capsys.readouterr().out


def test_just_after_midnight_yesterdays_last_candle_counts(tmp_path: Path) -> None:
    midnight = datetime(2026, 12, 18, tzinfo=UTC)
    CandleStore(tmp_path).write("BTC-PERPETUAL", [candle(midnight - THIRTY_S)])
    assert health.check("candles", tmp_path, "BTC-PERPETUAL", midnight + timedelta(seconds=20)) == 0


def test_the_candles_age_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    now = datetime.now(UTC)
    CandleStore(tmp_path).write("ETH-PERPETUAL", [candle(now - timedelta(seconds=45))])
    argv = ["--root", str(tmp_path), "age", "--instrument", "ETH-PERPETUAL"]
    assert main(argv) == 0
    assert "ETH-PERPETUAL 30s candles" in capsys.readouterr().out
    assert main([*argv, "--max-age", "1"]) == 1
    assert health.main(["candles", "ETH-PERPETUAL", "--root", str(tmp_path)]) == 0


def fake_get(url: str) -> Any:
    return json.loads(FIXTURE.read_text())


def test_a_fresh_wall_row_is_healthy_and_a_stale_one_is_not(tmp_path: Path) -> None:
    WallStore(tmp_path).append(snapshot("BTC", NOW.replace(second=0), fake_get))
    assert health.check("walls", tmp_path, "BTC", NOW) == 0
    assert health.check("walls", tmp_path, "BTC", NOW + timedelta(minutes=3)) == 1
    assert health.check("walls", tmp_path, "ETH", NOW) == 1  # only the bot's asset counts


def test_the_walls_age_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADL_ASSET", "BTC")
    WallStore(tmp_path).append(
        snapshot("BTC", datetime.now(UTC).replace(second=0, microsecond=0), fake_get)
    )
    assert walls_main(["age", "--root", str(tmp_path)]) == 0
    assert walls_main(["age", "--root", str(tmp_path / "empty")]) == 1


def test_the_flow_check_reads_what_the_flow_store_writes(tmp_path: Path) -> None:
    store = FlowStore(tmp_path)
    store.write_latest("BTC-PERPETUAL", NOW, NOW)
    assert health.flow_last_end(tmp_path, "BTC-PERPETUAL") == NOW
    # C10's flow limit, 1.5 s since 2026-12-28 (was 1 s).
    assert health.check("flow", tmp_path, "BTC-PERPETUAL", NOW + timedelta(seconds=1.5)) == 0
    assert health.check("flow", tmp_path, "BTC-PERPETUAL", NOW + timedelta(seconds=1.7)) == 1


def test_the_health_module_stays_light() -> None:
    """Docker runs it every 30 s: it must not pull in DuckDB, httpx or pydantic."""
    code = (
        "import sys, agentic_daytrade_lab.data.health; "
        "print(sorted({'duckdb', 'httpx', 'pydantic', 'langgraph'} & set(sys.modules)))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


# --- the image: nothing but the package, no secrets, not root ---------------------------------


def test_the_build_context_excludes_secrets_and_local_state() -> None:
    """Given the .dockerignore, then no .env, venv, data, git or agent state reaches the image."""
    lines = (ROOT / ".dockerignore").read_text().splitlines()
    patterns = {line.strip() for line in lines if line.strip() and not line.startswith("#")}
    assert "*" in patterns  # everything out first, then only the package let back in
    allowed = {p for p in patterns if p.startswith("!")}
    assert allowed == {
        "!pyproject.toml",
        "!README.md",
        "!LICENSE",
        "!src/",
        "!frontend/",
        "!docs/research/",  # the studies the analyst reads (#180): text, no secrets
        "!docs/guide/",  # the Help guide's markdown, bundled into the page (#372): text, no secrets
    }
    for name in (".env", ".env.*", ".venv", "data/", ".git", ".claude/", ".adl/"):
        assert name in patterns
    # the page's sources only: a local build or node_modules never reaches the image
    for name in ("frontend/node_modules/", "frontend/dist/"):
        assert name in patterns


def test_the_page_stage_gets_the_help_guide_before_the_build() -> None:
    """#372: the page bundles `docs/guide/` (`frontend/src/lib/guideFiles.ts`, `../docs/guide` from
    `/frontend`), so the page stage copies it to `/docs/guide` before `npm run build`."""
    text = (ROOT / "Dockerfile").read_text()
    page = text.split("FROM python:3.13-slim")[0]
    assert "COPY docs/guide /docs/guide" in page
    assert page.index("COPY docs/guide /docs/guide") < page.index("RUN npm run build")


def test_the_dockerfile_installs_the_package_as_a_non_root_user() -> None:
    text = (ROOT / "Dockerfile").read_text()
    assert text.count("FROM python:3.13-slim") == 2
    assert "COPY . " not in text and ".env" not in text.replace("# ", "")
    users = [line.split()[1] for line in text.splitlines() if line.startswith("USER ")]
    assert users == ["adl"]
    assert "ARG " not in text and "ENV " in text
    assert not any(name in text for name in SECRET_NAMES)


@pytest.mark.skipif(not os.environ.get("ADL_TEST_IMAGE"), reason="set ADL_TEST_IMAGE=<built image>")
def test_the_built_image_has_no_env_file_and_runs_as_non_root() -> None:
    image = os.environ["ADL_TEST_IMAGE"]
    script = (
        "id -u; find / -xdev \\( -name '.env' -o -name '.env.*' \\) -print 2>/dev/null; "
        "test ! -e /app/.git && adl-candles --help >/dev/null && echo ok"
    )
    out = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "sh", image, "-c", script],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert out[0] != "0"
    assert out[1:] == ["ok"], f"unexpected files in the image: {out[1:-1]}"
    env = subprocess.run(
        ["docker", "image", "inspect", "-f", "{{json .Config.Env}}", image],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert not any(name in env for name in SECRET_NAMES)


# --- compose: one service per process, restarted, healthy, no keys ----------------------------


def compose() -> dict[str, Any]:
    yaml = pytest.importorskip("yaml")
    loaded: dict[str, Any] = yaml.safe_load((ROOT / "compose.yaml").read_text())
    return loaded


def test_one_service_per_recorder_each_restarted_unless_stopped() -> None:
    services = compose()["services"]
    assert set(services) == {
        "recorder",
        "walls",
        "flow",
        "xmarkets",
        "retention",
        "monitor",
        "books",
        "bot",
        "analyst",
        "markets",
        "tvhook",  # ADR 0010: TradingView's alerts, and the tunnel that reaches it
        "tunnel",
    }
    loops = ("retention", "markets")  # sleep loops in a shell
    commands = {name: s["command"][:2] for name, s in services.items() if name not in loops}
    assert commands == {
        "recorder": ["adl-candles", "record"],
        "walls": ["adl-walls", "record"],
        "flow": ["adl-flow", "record"],
        "xmarkets": ["adl-xmarkets", "record"],
        "monitor": ["adl-monitor", "--host"],
        "books": ["adl-books"],
        "bot": ["adl-bot", "--root"],
        "analyst": ["adl-analyst", "--root"],
        "tvhook": ["adl-tvhook", "--root"],
        "tunnel": ["tunnel", "--no-autoupdate"],  # cloudflared's own image
    }
    assert "adl-candles retain" in services["retention"]["command"][-1]
    assert "adl-research --root /app/research-data markets" in services["markets"]["command"][-1]
    for name, service in services.items():
        restart = "on-failure:3" if name == "bot" else "unless-stopped"
        assert service["restart"] == restart, name
        if name == "tunnel":  # cloudflared forwards to tvhook: it reads and writes no data
            assert "volumes" not in service
            continue
        assert any(v.endswith((":/app/data", ":/app/data:ro")) for v in service["volumes"])


def test_the_bot_is_not_started_by_default_and_writes_only_its_own_volume() -> None:
    """#109: the bot places orders, so `up` never starts it (a profile the owner names); it
    reads the recorders' data read only and writes only its journal volume, which the monitor
    mounts read only."""
    services = compose()["services"]
    bot = services["bot"]
    assert bot["profiles"] == ["bot"]
    # ADR 0010: the TradingView receiver and its tunnel are off until the owner sets them up
    assert services["tvhook"]["profiles"] == services["tunnel"]["profiles"] == ["tvhook"]
    others = {"bot", "tvhook", "tunnel"}
    assert all("profiles" not in s for name, s in services.items() if name not in others)
    assert bot["volumes"] == [
        "${ADL_DATA_DIR:-data}:/app/data:ro",
        "bot:/app/bot",
        "settings:/app/settings:ro",  # the shadow thresholds, read only (#178)
        "manual:/app/manual:ro",  # the monitor's manual commands, read only (#269)
    ]
    assert bot["command"][-1] == "run" and "/app/bot" in bot["command"]
    assert "bot:/app/bot:ro" in services["monitor"]["volumes"]
    assert "/app/bot" in services["monitor"]["command"]
    assert "bot" in compose()["volumes"]


def test_the_monitor_is_published_on_this_machine_only() -> None:
    """No login yet (#27): the page's port is bound to the host's loopback, and it reads the
    shared data without being able to change it."""
    monitor = compose()["services"]["monitor"]
    assert monitor["ports"] == ["127.0.0.1:${ADL_MONITOR_PORT:-8000}:8000"]
    assert monitor["volumes"] == [
        "${ADL_DATA_DIR:-data}:/app/data:ro",
        "bot:/app/bot:ro",
        "settings:/app/settings",  # the Settings page's only writable mount (#166)
        "reports:/app/reports:ro",  # the analyst's reports (#180)
        "cases:/app/cases",  # the owner's cases journal (#203)
        "manual:/app/manual",  # the owner's manual commands for the bot (#269)
        # BTC and markets' summary (#217): only that folder of the research store, read only
        "${ADL_RESEARCH_DATA_DIR:-./research-data}/cross_asset:/app/research-data/cross_asset:ro",
    ]
    assert "/api/health" in " ".join(monitor["healthcheck"]["test"])


def test_the_analyst_reads_the_bot_and_the_data_and_writes_only_its_reports() -> None:
    """#180: the analyst never changes the bot. It mounts the journal and the data read only,
    writes only its reports volume (which the monitor reads, read only), gets no API key (a
    local model, Ollama on the host, at night) and runs its own night schedule."""
    services = compose()["services"]
    analyst = services["analyst"]
    assert analyst["volumes"] == [
        "${ADL_DATA_DIR:-data}:/app/data:ro",
        "bot:/app/bot:ro",
        "reports:/app/reports",
        "cases:/app/cases:ro",  # the owner's cases (#203), read only
        "${ADL_RESEARCH_DATA_DIR:-./research-data}:/app/research-data:ro",
    ]
    assert analyst["command"][-1] == "schedule"
    assert "/app/reports" in analyst["command"] and "/app/bot" in analyst["command"]
    assert "profiles" not in analyst
    assert "/app/reports" in services["monitor"]["command"]
    assert "reports" in compose()["volumes"]


def test_the_markets_job_writes_only_the_research_store_s_cross_asset_folder() -> None:
    """#217: a light job twice a day, outside the bot. It reads the live data and the research
    store read only and writes only `cross_asset/`; no key (public sources); the bot never
    mounts the research store."""
    services = compose()["services"]
    markets = services["markets"]
    assert markets["volumes"] == [
        "${ADL_DATA_DIR:-data}:/app/data:ro",
        "${ADL_RESEARCH_DATA_DIR:-./research-data}:/app/research-data:ro",
        "${ADL_RESEARCH_DATA_DIR:-./research-data}/cross_asset:/app/research-data/cross_asset",
    ]
    loop = markets["command"][-1]
    assert "--data-root /app/data" in loop and "sleep 43200" in loop and "trap" in loop
    assert "profiles" not in markets
    assert not any("research-data" in v for v in services["bot"]["volumes"])


def test_each_recorder_has_a_health_check_on_its_own_data() -> None:
    services = compose()["services"]
    names = ("recorder", "walls", "flow", "xmarkets")
    tests = {name: services[name]["healthcheck"]["test"] for name in names}
    module = ["CMD", "python", "-m", "agentic_daytrade_lab.data.health"]
    assert tests == {
        "recorder": [*module, "candles", "${ADL_ASSET:-BTC}-PERPETUAL"],
        "walls": [*module, "walls", "${ADL_ASSET:-BTC}"],
        "flow": [*module, "flow", "${ADL_ASSET:-BTC}-PERPETUAL"],
        "xmarkets": [*module, "xmarkets", "QQQUSDT"],  # #328: the cross-asset bars
    }


def test_the_bot_turns_unhealthy_when_not_connected_for_5_minutes(tmp_path: Path) -> None:
    """#242: the bot stamps its journal volume while its order client is connected; the
    compose healthcheck reads that stamp, so `docker ps` shows `unhealthy` after 5 minutes."""
    check = compose()["services"]["bot"]["healthcheck"]
    module = ["CMD", "python", "-m", "agentic_daytrade_lab.data.health"]
    assert check["test"] == [*module, "bot", "${ADL_ASSET:-BTC}", "--root", "/app/bot"]
    assert health.MAX_AGE_S["bot"] == 300.0
    assert health.check("bot", tmp_path, "BTC", NOW) == 1  # never connected
    health.write_bot_connected(tmp_path, "BTC", NOW)
    assert health.check("bot", tmp_path, "BTC", NOW + timedelta(minutes=5)) == 0
    assert health.check("bot", tmp_path, "BTC", NOW + timedelta(minutes=5, seconds=1)) == 1


MONITOR_KEY = (
    "DERIBIT_READ_CLIENT_ID",
    "DERIBIT_READ_CLIENT_SECRET",
    "DERIBIT_ENV",
    # the flow's own mainnet read-only key (#102), for the raw channels
    "DERIBIT_MAINNET_READ_CLIENT_ID",
    "DERIBIT_MAINNET_READ_CLIENT_SECRET",
)


BOT_KEY = ("DERIBIT_CLIENT_ID", "DERIBIT_CLIENT_SECRET", "DERIBIT_ENV")
"""The bot's trading key (#109): its own sub-account, testnet only."""


def test_the_recorders_get_no_api_keys() -> None:
    """The recorders read public data: .env is not passed whole, only ADL_ settings are. The
    monitor also gets its read-only Deribit keys (#30, #102), and the books (#106) the testnet one.
    Only the bot (#109) gets the trading key, with DERIBIT_ENV fixed to testnet."""
    text = (ROOT / "compose.yaml").read_text()
    assert not any(name in text for name in SECRET_NAMES)
    assert text.count("DERIBIT_CLIENT_ID=") == 1 and text.count("DERIBIT_CLIENT_SECRET=") == 1
    for name, service in compose()["services"].items():
        assert "env_file" not in service
        names = [item.split("=", 1)[0] for item in service["environment"]]
        extra = [n for n in names if not n.startswith("ADL_")]
        expected = {
            "monitor": list(MONITOR_KEY),
            "books": list(MONITOR_KEY[:3]),
            "bot": list(BOT_KEY),
            # ADR 0010: cloudflared reads its tunnel token from TUNNEL_TOKEN only
            "tunnel": ["TUNNEL_TOKEN"],
        }
        assert extra == expected.get(name, []), name
    assert "DERIBIT_ENV=testnet" in compose()["services"]["bot"]["environment"]


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker is not installed")
def test_docker_compose_accepts_the_file() -> None:
    result = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "compose.yaml"), "config", "-q"],
        capture_output=True,
        text=True,
        env={**os.environ, "ADL_ASSET": "BTC"},
    )
    if "Cannot connect" in result.stderr or "is not a docker command" in result.stderr:
        pytest.skip("docker compose is not available here")
    assert result.returncode == 0, result.stderr


# --- scripts/deploy.sh, against a fake docker that records its calls --------------------------

FAKE_DOCKER = """#!/usr/bin/env bash
echo "ADL_IMAGE_TAG=${ADL_IMAGE_TAG:-} ADL_ASSET=${ADL_ASSET:-} docker $*" >> "$DOCKER_CALLS"
case "$*" in
  *adl-guard*)
    # The guard's answers in turn, one a line of $FAKE_GUARD ("0" quiet, "1" busy, "127" absent);
    # the last one repeats.
    code="$(head -n 1 "$FAKE_GUARD")"
    [ "$(wc -l < "$FAKE_GUARD")" -gt 1 ] && sed -i.bak 1d "$FAKE_GUARD"
    case "$code" in
      0) echo "quiet: no open trade" ;;
      1) echo "busy: price 45,300.0 inside the call range 45,272.5-45,727.5" ;;
    esac
    exit "$code" ;;
  *"adl-bot "*" start"*)
    # The bot's own `start` (#373): with $FAKE_OWNER_PAUSE the owner paused Auto from the
    # monitor, and only `start --owner` lifts it.
    if [ -n "${FAKE_OWNER_PAUSE:-}" ] && [[ "$*" != *"--owner"* ]]; then
      echo "bot BTC: Auto stays paused: the owner paused it at 09:12 BRT from the monitor" >&2
      exit 1
    fi ;;
  *" up -d "*)
    # Remember what was (re)created: "all" for the whole stack, else the service named last.
    last="${*: -1}"
    case "$last" in -*) last=all ;; esac
    touch "$DOCKER_CALLS.up.$last" ;;
  *"--status running bot"*) [ -n "${FAKE_BOT_RUNNING:-}" ] && echo "c0ffee-bot" ;;
  *"--status running tvhook"*) [ -n "${FAKE_TVHOOK_RUNNING:-}" ] && echo "c0ffee-tvhook" ;;
  *"--status running"*) [ -n "${FAKE_DOWN:-}" ] || echo "c0ffee" ;;
  *" ps -q "*) echo "c0ffee-${*: -1}" ;;
  *"{{.Image}}"*)
    # A service in $FAKE_OLD runs the old image until it is recreated; `up` without a service
    # name recreates every service but the bot (its profile is not named).
    service="${*: -1}"; service="${service#c0ffee-}"
    if [[ " ${FAKE_OLD:-} " == *" $service "* ]] && [ ! -e "$DOCKER_CALLS.up.$service" ] \
        && { [ "$service" = bot ] || [ ! -e "$DOCKER_CALLS.up.all" ]; }; then
      echo "sha256:01d0000000000000000000"
    else
      echo "sha256:4e3000000000000000000000"
    fi ;;
  *"{{.Config.Image}}"*) echo "ghcr.io/rchau73/agentic-daytrade-lab:${ADL_IMAGE_TAG:-local}" ;;
  *"org.opencontainers.image.source"*)
    # An image's source label, from $FAKE_LABELS ("id label" lines); none: no label.
    [ -n "${FAKE_LABELS:-}" ] && awk -v id="${*: -1}" '$1 == id { print $2 }' "$FAKE_LABELS" ;;
  "image inspect -f {{.Id}} "*)
    # With $FAKE_TAGS ("ref id" lines, `docker tag` appends), a ref not in it is no image.
    if [ -n "${FAKE_TAGS:-}" ]; then
      found="$(awk -v ref="${*: -1}" '$1 == ref { id = $2 } END { print id }' "$FAKE_TAGS")"
      [ -n "$found" ] || exit 1
      echo "$found"
    else
      echo "sha256:4e3000000000000000000000"
    fi ;;
  "image inspect"*) echo "sha256:4e3000000000000000000000" ;;
  "tag "*)
    [ -n "${FAKE_TAGS:-}" ] && echo "$3 $2" >> "$FAKE_TAGS" ;;
  "images "*) [ -n "${FAKE_IMAGES:-}" ] && cat "$FAKE_IMAGES" ;;
  inspect*) echo "${FAKE_STATE:-running healthy}" ;;
esac
exit 0
"""


def run_deploy(
    tmp_path: Path,
    *args: str,
    state: str = "running healthy",
    guard: tuple[int, ...] = (0,),
    **env: str,
) -> tuple[int, str, list[str]]:
    answers = tmp_path / "guard"
    answers.write_text("".join(f"{code}\n" for code in guard))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    calls = tmp_path / "calls.log"
    calls.write_text("")
    for marker in tmp_path.glob("calls.log.up.*"):
        marker.unlink()
    base = {k: v for k, v in os.environ.items() if not k.startswith("ADL_")}
    result = subprocess.run(
        ["bash", str(DEPLOY), *args],
        capture_output=True,
        text=True,
        env={
            **base,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "DOCKER_CALLS": str(calls),
            "FAKE_STATE": state,
            "FAKE_GUARD": str(answers),
            "ADL_DEPLOY_WAIT": "0",
            "ADL_GUARD_EVERY": "1",
            **env,
        },
        timeout=60,
    )
    return result.returncode, result.stdout + result.stderr, calls.read_text().splitlines()


def actions(calls: list[str]) -> list[str]:
    """The calls that change something: not the reads (`ps`, `inspect`) of the stack's state."""
    return [c for c in calls if " ps " not in c and " inspect " not in c]


def restarts(calls: list[str]) -> list[str]:
    """The calls that start or restart services."""
    return [c for c in calls if " up -d " in c]


def guard_calls(calls: list[str]) -> list[str]:
    return [c for c in calls if "adl-guard" in c]


def test_the_script_is_valid_bash_and_executable() -> None:
    assert subprocess.run(["bash", "-n", str(DEPLOY)]).returncode == 0
    assert os.access(DEPLOY, os.X_OK)


@pytest.mark.parametrize(
    "args",
    [(), ("restart",), ("logs", "nope"), ("up", "--tag"), ("up", "--forced"), ("down", "now")],
)
def test_bad_arguments_print_usage_and_exit_2(tmp_path: Path, args: tuple[str, ...]) -> None:
    code, _, calls = run_deploy(tmp_path, *args, ADL_ASSET="BTC")
    assert code == 2
    assert calls == [] or all(" up " not in c and " down" not in c for c in calls)


def test_help_exits_0(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "--help", ADL_ASSET="BTC")
    assert code == 0 and "deploy.sh up" in out


def test_up_builds_starts_and_waits_for_the_recorders(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "up", ADL_ASSET="BTC")
    assert code == 0, out
    assert actions(calls)[0] == (
        "ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc build recorder"
    )
    assert "up -d --no-build" in restarts(calls)[0]
    assert "healthy: recorder walls monitor" in out


def test_up_with_a_tag_pulls_that_image_and_does_not_build(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "up", "--tag", "abc1234", ADL_ASSET="BTC")
    assert code == 0, out
    assert actions(calls)[0].endswith("docker compose -p adl-btc pull")
    assert restarts(calls)[0].startswith("ADL_IMAGE_TAG=abc1234 ")
    assert "up -d --no-build" in restarts(calls)[0]


# --- the guard before a restart (#124) --------------------------------------------------------


def test_no_deploy_at_the_wall(tmp_path: Path) -> None:
    """Given the last price 45,300 and the call range 45,272.5-45,727.5, when the owner runs
    deploy.sh up, then nothing restarts and it says "busy: price inside the call range"."""
    code, out, calls = run_deploy(tmp_path, "up", guard=(1,), ADL_ASSET="BTC")
    assert code == 1
    assert "busy: price 45,300.0 inside the call range" in out
    assert "nothing restarted" in out
    assert actions(calls)[0].endswith("build recorder")  # the build is allowed while busy
    assert restarts(calls) == []


def test_no_deploy_during_a_trade(tmp_path: Path) -> None:
    """Given the bot has an open trade (the guard is busy), then deploy.sh up refuses, unless
    --force, which restarts with a warning."""
    code, _, calls = run_deploy(tmp_path, "up", guard=(1,), ADL_ASSET="BTC")
    assert code == 1 and restarts(calls) == []
    code, out, calls = run_deploy(tmp_path, "up", "--force", guard=(1,), ADL_ASSET="BTC")
    assert code == 0, out
    assert "WARNING: --force" in out
    assert len(restarts(calls)) == 1


def test_the_guard_runs_in_the_running_monitor_on_its_read_only_mounts(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "up", ADL_ASSET="BTC")
    assert code == 0, out
    assert guard_calls(calls) == [
        "ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc exec -T monitor "
        "adl-guard --root /app/data --journal-root /app/bot"
    ]
    # the guard is asked after the build and before the restart
    assert calls.index(guard_calls(calls)[0]) < calls.index(restarts(calls)[0])
    assert "quiet: no open trade" in out


def test_an_image_without_the_guard_asks_it_in_the_image_just_built(tmp_path: Path) -> None:
    """The first deploy of #124: the running monitor's image has no adl-guard (exit 127), so the
    guard runs once in a one-off container of the new image, with the monitor's mounts."""
    code, out, calls = run_deploy(tmp_path, "up", guard=(127, 0), ADL_ASSET="BTC")
    assert code == 0, out
    assert "run --rm --no-deps -T monitor adl-guard" in guard_calls(calls)[1]


def test_a_stack_that_is_down_is_quiet(tmp_path: Path) -> None:
    """Nothing runs, so nothing is at risk: up starts it without asking the guard."""
    code, out, calls = run_deploy(tmp_path, "up", guard=(1,), FAKE_DOWN="1", ADL_ASSET="BTC")
    assert code == 0, out
    assert "quiet: stack adl-btc is down, nothing at risk" in out
    assert guard_calls(calls) == [] and len(restarts(calls)) == 1
    code, out, _ = run_deploy(tmp_path, "guard", guard=(1,), FAKE_DOWN="1", ADL_ASSET="BTC")
    assert code == 0 and "is down" in out


def test_up_wait_restarts_once_the_guard_is_quiet(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "up", "--wait", guard=(1, 1, 0), ADL_ASSET="BTC")
    assert code == 0, out
    assert len(guard_calls(calls)) == 3 and len(restarts(calls)) == 1
    assert out.count("waiting 1s for the guard") == 2


def test_up_wait_times_out_and_restarts_nothing(tmp_path: Path) -> None:
    code, out, calls = run_deploy(
        tmp_path, "up", "--wait", guard=(1,), ADL_GUARD_MAX_WAIT="2", ADL_ASSET="BTC"
    )
    assert code == 1
    assert "still busy after 2s; nothing restarted" in out
    assert len(guard_calls(calls)) == 3 and restarts(calls) == []


def test_a_guard_that_cannot_run_counts_as_busy(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "up", guard=(2,), ADL_ASSET="BTC")
    assert code == 1 and "could not run (exit 2)" in out and restarts(calls) == []


def test_build_only_builds_even_while_busy(tmp_path: Path) -> None:
    code, _, calls = run_deploy(tmp_path, "build", guard=(1,), ADL_ASSET="BTC")
    assert code == 0
    assert calls == ["ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc build recorder"]


def test_the_guard_command_passes_the_answer_on(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "guard", guard=(1,), ADL_ASSET="BTC")
    assert code == 1 and "busy: price" in out
    code, out, _ = run_deploy(tmp_path, "guard", guard=(0,), ADL_ASSET="BTC")
    assert code == 0 and "quiet" in out


def test_start_and_stop_bot_never_ask_the_guard(tmp_path: Path) -> None:
    for command in ("start-bot", "stop-bot"):
        code, _, calls = run_deploy(tmp_path, command, guard=(1,), ADL_ASSET="BTC")
        assert code == 0 and guard_calls(calls) == []


def test_up_fails_when_a_recorder_is_unhealthy(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "up", state="running unhealthy", ADL_ASSET="BTC")
    assert code == 1 and "unhealthy" in out


def test_up_fails_when_the_recorders_are_not_healthy_in_time(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "up", state="running starting", ADL_ASSET="BTC")
    assert code == 1 and "not healthy after 0s" in out


def test_down_keeps_the_data_volume(tmp_path: Path) -> None:
    code, _, calls = run_deploy(tmp_path, "down", ADL_ASSET="ETH")
    assert code == 0
    assert calls == ["ADL_IMAGE_TAG= ADL_ASSET=ETH docker compose -p adl-eth --profile bot down"]


def test_up_never_starts_the_bot(tmp_path: Path) -> None:
    code, _, calls = run_deploy(tmp_path, "up", ADL_ASSET="BTC")
    assert code == 0
    # only the read-only `ps` (is anything running, the bot included?) names the bot's profile
    assert not any("--profile bot" in c for c in calls if " ps -q " not in c)
    assert not any(" up " in c and c.endswith(" bot") for c in calls)


# --- the bot follows the deploy (#133) --------------------------------------------------------


def bot_line(out: str) -> str:
    """The bot's line of the status table `up` prints at the end."""
    return next(line for line in out.splitlines() if line.startswith("bot "))


def test_a_running_bot_follows_the_deploy(tmp_path: Path) -> None:
    """Given the bot is running on an older image, when deploy.sh up restarts the stack, then
    the bot runs the new image."""
    code, out, calls = run_deploy(
        tmp_path, "up", FAKE_BOT_RUNNING="1", FAKE_OLD="recorder walls bot", ADL_ASSET="BTC"
    )
    assert code == 0, out
    assert restarts(calls) == [
        "ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc up -d --no-build "
        "--remove-orphans",
        "ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc --profile bot up -d "
        "--no-build --no-deps bot",
    ]
    # after the guard, never before it
    assert calls.index(guard_calls(calls)[-1]) < calls.index(restarts(calls)[0])
    assert "recreating the running bot on the new image" in out
    assert "image 4e3000000000" in bot_line(out) and "OLD IMAGE" not in out


def test_a_running_bot_follows_a_pulled_tag(tmp_path: Path) -> None:
    code, out, calls = run_deploy(
        tmp_path, "up", "--tag", "abc1234", FAKE_BOT_RUNNING="1", ADL_ASSET="BTC"
    )
    assert code == 0, out
    assert restarts(calls)[1].startswith("ADL_IMAGE_TAG=abc1234 ")
    assert restarts(calls)[1].endswith("--profile bot up -d --no-build --no-deps bot")


def test_a_running_tradingview_receiver_follows_the_deploy(tmp_path: Path) -> None:
    """ADR 0010: when the receiver runs, `up` recreates it on the new image; else it stays off."""
    code, out, calls = run_deploy(tmp_path, "up", FAKE_TVHOOK_RUNNING="1", ADL_ASSET="BTC")
    assert code == 0, out
    assert restarts(calls)[-1].endswith("--profile tvhook up -d --no-build --no-deps tvhook")
    _, out, calls = run_deploy(tmp_path, "up", ADL_ASSET="BTC")
    assert "TradingView receiver" not in out and len(restarts(calls)) == 1


def test_a_stopped_bot_stays_stopped(tmp_path: Path) -> None:
    """Given the bot is not running, when deploy.sh up runs, then the bot is not started."""
    code, out, calls = run_deploy(tmp_path, "up", ADL_ASSET="BTC")
    assert code == 0, out
    assert len(restarts(calls)) == 1 and not restarts(calls)[0].endswith(" bot")
    assert "recreating the running bot" not in out


def test_a_refused_deploy_leaves_the_running_bot_alone(tmp_path: Path) -> None:
    """The guard refuses while the bot has a trade open: nothing restarts, the bot neither."""
    code, _, calls = run_deploy(tmp_path, "up", guard=(1,), FAKE_BOT_RUNNING="1", ADL_ASSET="BTC")
    assert code == 1 and restarts(calls) == []


def test_force_says_the_bot_restarts_and_resumes_from_its_journal(tmp_path: Path) -> None:
    code, out, calls = run_deploy(
        tmp_path, "up", "--force", guard=(1,), FAKE_BOT_RUNNING="1", ADL_ASSET="BTC"
    )
    assert code == 0, out
    assert "WARNING: --force" in out
    assert "the bot restarts on the new image and resumes its trade from the journal" in out
    assert restarts(calls)[-1].endswith("--profile bot up -d --no-build --no-deps bot")
    # no bot running: nothing to say about it
    _, out, _ = run_deploy(tmp_path, "up", "--force", guard=(1,), ADL_ASSET="BTC")
    assert "the bot restarts" not in out


def test_status_shows_an_old_image(tmp_path: Path) -> None:
    """Given a service running an older image, then deploy.sh status flags it."""
    code, out, _ = run_deploy(tmp_path, "status", FAKE_OLD="walls", ADL_ASSET="BTC")
    assert code == 0, out
    lines = {line.split()[0]: line for line in out.splitlines() if line.split()}
    assert "image 01d000000000" in lines["walls"]  # the id shortened, "sha256:" dropped
    old = "OLD IMAGE: ghcr.io/rchau73/agentic-daytrade-lab:local is now 4e3000000000"
    assert old in lines["walls"]
    for service in ("recorder", "flow", "monitor", "bot"):
        assert "image 4e3000000000" in lines[service] and "OLD IMAGE" not in lines[service]


def test_stop_bot_writes_the_switch_and_keeps_the_stops(tmp_path: Path) -> None:
    """`stop-bot` runs the bot's own `stop` on its volume: the running bot cancels its resting
    entries and places no new one; nothing here cancels a stop or closes the position."""
    code, out, calls = run_deploy(tmp_path, "stop-bot", ADL_ASSET="BTC")
    assert code == 0, out
    assert calls == [
        "ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc --profile bot run --rm "
        "--no-deps -T bot adl-bot --root /app/data --journal-root /app/bot stop"
    ]
    assert "keeps its stops" in out
    code, _, calls = run_deploy(tmp_path, "stop-bot", "--flatten", ADL_ASSET="BTC")
    assert code == 0 and calls[0].endswith(" stop --flatten")
    code, _, _ = run_deploy(tmp_path, "stop-bot", "--now", ADL_ASSET="BTC")
    assert code == 2


def test_start_bot_allows_entries_then_starts_the_bot_service(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "start-bot", ADL_ASSET="BTC")
    assert code == 0, out
    assert calls[0].endswith("adl-bot --root /app/data --journal-root /app/bot start")
    assert calls[1].endswith("docker compose -p adl-btc --profile bot up -d --no-build bot")
    assert "places orders" in out


def test_start_bot_refuses_the_owners_pause_and_starts_nothing(tmp_path: Path) -> None:
    """#373: a deploy after the owner paused Auto from the monitor. The PM's start-bot exits 1,
    Auto stays paused (the bot's own `start` refused to clear it) and the bot is not started."""
    code, out, calls = run_deploy(tmp_path, "start-bot", ADL_ASSET="BTC", FAKE_OWNER_PAUSE="1")
    assert code == 1, out
    assert "the owner paused it at 09:12 BRT" in out and "from the monitor" in out
    assert "Auto stays paused" in out and "not started" in out
    assert calls[0].endswith("adl-bot --root /app/data --journal-root /app/bot start")
    assert restarts(calls) == [] and "places orders" not in out


def test_start_bot_owner_is_the_owners_own_override(tmp_path: Path) -> None:
    code, out, calls = run_deploy(
        tmp_path, "start-bot", "--owner", ADL_ASSET="BTC", FAKE_OWNER_PAUSE="1"
    )
    assert code == 0, out
    assert calls[0].endswith("adl-bot --root /app/data --journal-root /app/bot start --owner")
    assert calls[1].endswith("docker compose -p adl-btc --profile bot up -d --no-build bot")
    code, _, calls = run_deploy(tmp_path, "start-bot", "--now", ADL_ASSET="BTC")
    assert code == 2 and calls == []


def test_the_usage_names_the_owners_override(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "--help", ADL_ASSET="BTC")
    assert code == 0 and "start-bot --owner" in out and "(no build, no pull" in out


def test_logs_of_one_service(tmp_path: Path) -> None:
    code, _, calls = run_deploy(tmp_path, "logs", "flow", "--follow", ADL_ASSET="BTC")
    assert code == 0
    assert calls == [
        "ADL_IMAGE_TAG= ADL_ASSET=BTC docker compose -p adl-btc logs --tail 200 --follow flow"
    ]


def test_status_shows_every_service(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "status", ADL_ASSET="BTC")
    assert code == 0
    for service in ("recorder", "walls", "flow", "xmarkets", "retention"):
        assert service in out


# --- the images: rollback-1, rollback-2 and pruning this project's older ones (#240) -----------

REPO = "ghcr.io/rchau73/agentic-daytrade-lab"
SOURCE = "https://github.com/rchau73/agentic-daytrade-lab"
NEW = "sha256:4e3000000000000000000000"  # what :local names after the build
PREVIOUS = "sha256:01d0000000000000000000"  # what the stack ran before (FAKE_OLD="recorder")
RB1, RB2 = "sha256:7b1000000000", "sha256:7b2000000000"

# `docker images` after the deploy tagged PREVIOUS rollback-1 and RB1 rollback-2: RB2 lost its
# tag. Then this project's older images, and another project's (optionsBot), and base images.
IMAGES = f"""\
{NEW} {REPO} local
{PREVIOUS} {REPO} rollback-1
{RB1} {REPO} rollback-2
{RB2} <none> <none>
sha256:5a5000000000 {REPO} abc1234
sha256:d4d000000000 {REPO} <none>
sha256:0dd000000000 <none> <none>
sha256:0b1000000000 ghcr.io/rchau73/optionsbot latest
sha256:0b2000000000 ghcr.io/rchau73/optionsbot rollback-1
sha256:0b3000000000 optionsbot-api local
sha256:0b4000000000 <none> <none>
sha256:0b5000000000 <none> <none>
sha256:0b6000000000 ghcr.io/rchau73/agentic-daytrade-lab-fork local
sha256:9f9000000000 python 3.13-slim
"""
LABELS = f"""\
{RB2} {SOURCE}
sha256:0dd000000000 {SOURCE}
sha256:0b4000000000 https://github.com/rchau73/optionsbot
sha256:0b6000000000 {SOURCE}-fork
"""


def deploy_with_images(
    tmp_path: Path, *args: str, extra_images: str = "", extra_tags: str = "", **env: str
) -> tuple[int, str, list[str]]:
    tags = tmp_path / "tags"
    tags.write_text(
        f"{REPO}:local {NEW}\n{REPO}:rollback-1 {RB1}\n{REPO}:rollback-2 {RB2}\n{extra_tags}"
    )
    (tmp_path / "images").write_text(IMAGES + extra_images)
    (tmp_path / "labels").write_text(LABELS)
    return run_deploy(
        tmp_path,
        *args,
        FAKE_TAGS=str(tags),
        FAKE_IMAGES=str(tmp_path / "images"),
        FAKE_LABELS=str(tmp_path / "labels"),
        ADL_ASSET="BTC",
        **env,
    )


def docker_calls(calls: list[str], verb: str) -> list[str]:
    return [c.split(" docker ", 1)[1] for c in calls if f" docker {verb} " in c]


def test_a_deploy_keeps_local_and_two_rollbacks_and_removes_only_this_project_s_older_images(
    tmp_path: Path,
) -> None:
    """Given a deploy succeeds, then :local, :rollback-1, :rollback-2 remain and older images of
    this project are removed; an optionsBot image is never removed."""
    code, out, calls = deploy_with_images(tmp_path, "up", FAKE_OLD="recorder")
    assert code == 0, out
    # the old rollback-1 shifts to rollback-2 first, then the previous image becomes rollback-1
    assert docker_calls(calls, "tag") == [
        f"tag {RB1} {REPO}:rollback-2",
        f"tag {PREVIOUS} {REPO}:rollback-1",
    ]
    assert calls.index(next(c for c in calls if " tag " in c)) > calls.index(restarts(calls)[0])
    removed = docker_calls(calls, "rmi")
    assert removed == [
        f"rmi {RB2}",  # the old rollback-2, untagged now, built here (its label)
        f"rmi {REPO}:abc1234",  # an older pulled sha
        "rmi sha256:d4d000000000",  # this repository, untagged
        "rmi sha256:0dd000000000",  # untagged, built from this repo's Dockerfile
    ]
    for image in ("sha256:0b", "optionsbot", "python", NEW, PREVIOUS, RB1, "-fork"):
        assert not any(image in r for r in removed), image
    assert "removed 4 older image(s) of this project" in out
    # one by one, never forced, never a prune of the machine
    assert not any("prune" in c for c in calls)
    assert not any("-f" in r.split() or "--force" in r for r in removed)


STABLE = "sha256:5b5000000000"


def test_a_deploy_never_prunes_a_stable_image(tmp_path: Path) -> None:
    """The owner's rollback points (2026-12-28): an image tagged :stable-<name> stays."""
    code, out, calls = deploy_with_images(
        tmp_path, "up", FAKE_OLD="recorder", extra_images=f"{STABLE} {REPO} stable-2026-12-28\n"
    )
    assert code == 0, out
    removed = docker_calls(calls, "rmi")
    assert removed and not any("stable" in r or STABLE in r for r in removed)


def test_mark_stable_tags_the_image_the_stack_runs_and_restarts_nothing(tmp_path: Path) -> None:
    code, out, calls = deploy_with_images(tmp_path, "mark-stable", "2026-12-28")
    assert code == 0, out
    assert docker_calls(calls, "tag") == [f"tag {NEW} {REPO}:stable-2026-12-28"]
    assert restarts(calls) == []
    assert "up --tag stable-2026-12-28 --force" in out
    for bad in ("", "a b", "../x", "-x"):
        code, _, _ = deploy_with_images(tmp_path, "mark-stable", bad)
        assert code == 2, bad


def test_up_with_a_kept_stable_tag_neither_pulls_nor_builds(tmp_path: Path) -> None:
    code, out, calls = deploy_with_images(
        tmp_path,
        "up",
        "--tag",
        "stable-2026-12-28",
        extra_tags=f"{REPO}:stable-2026-12-28 {STABLE}\n",
    )
    assert code == 0, out
    assert "using the kept image" in out
    assert not any(c.endswith(" pull") or " build " in c for c in calls)
    assert restarts(calls)[0].startswith("ADL_IMAGE_TAG=stable-2026-12-28 ")
    # a stable tag not kept here is pulled, as any other tag
    code, out, calls = deploy_with_images(tmp_path, "up", "--tag", "stable-1999-01-01")
    assert code == 0, out
    assert any(c.endswith("docker compose -p adl-btc pull") for c in calls)


def test_a_deploy_of_the_same_image_moves_no_tag(tmp_path: Path) -> None:
    code, out, calls = deploy_with_images(tmp_path, "up")
    assert code == 0, out
    assert docker_calls(calls, "tag") == []


def test_an_unhealthy_deploy_keeps_every_image_and_points_to_rollback(tmp_path: Path) -> None:
    code, out, calls = deploy_with_images(
        tmp_path, "up", FAKE_OLD="recorder", FAKE_STATE="running unhealthy"
    )
    assert code == 1
    assert docker_calls(calls, "rmi") == [] and docker_calls(calls, "images") == []
    # the image that ran before is rollback-1 already, so the owner can go back to it
    assert docker_calls(calls, "tag")[-1] == f"tag {PREVIOUS} {REPO}:rollback-1"
    assert "scripts/deploy.sh rollback runs rollback-1" in out


def test_a_refused_deploy_touches_no_image(tmp_path: Path) -> None:
    code, _, calls = deploy_with_images(tmp_path, "up", guard=(1,), FAKE_OLD="recorder")
    assert code == 1
    assert docker_calls(calls, "tag") == [] and docker_calls(calls, "rmi") == []


def test_another_image_name_is_never_pruned(tmp_path: Path) -> None:
    """ADL_IMAGE set to another repository: nothing is tagged or removed."""
    code, out, calls = deploy_with_images(
        tmp_path, "up", FAKE_OLD="recorder", ADL_IMAGE="ghcr.io/someone/else"
    )
    assert code == 0, out
    assert docker_calls(calls, "tag") == [] and docker_calls(calls, "rmi") == []


def test_rollback_runs_rollback_1_behind_the_guard_and_removes_nothing(tmp_path: Path) -> None:
    code, out, calls = deploy_with_images(tmp_path, "rollback")
    assert code == 0, out
    assert "rolling stack adl-btc back to" in out
    assert not any(" build " in c or c.endswith(" pull") for c in calls)
    assert restarts(calls)[0].startswith("ADL_IMAGE_TAG=rollback-1 ")
    assert calls.index(guard_calls(calls)[0]) < calls.index(restarts(calls)[0])
    assert docker_calls(calls, "tag") == [] and docker_calls(calls, "rmi") == []
    code, _, calls = deploy_with_images(tmp_path, "rollback", guard=(1,))
    assert code == 1 and restarts(calls) == []
    code, _, _ = deploy_with_images(tmp_path, "rollback", "--tag", "abc")
    assert code == 2


def test_rollback_without_a_rollback_image_restarts_nothing(tmp_path: Path) -> None:
    tags = tmp_path / "tags"
    tags.write_text(f"{REPO}:local {NEW}\n")
    code, out, calls = run_deploy(tmp_path, "rollback", FAKE_TAGS=str(tags), ADL_ASSET="BTC")
    assert code == 1 and "nothing to roll back to" in out
    assert restarts(calls) == []


def test_the_script_never_prunes_the_machine() -> None:
    """Another project's containers run here: no machine-wide prune, no forced removal."""
    text = DEPLOY.read_text()
    for forbidden in ("image prune", "system prune", "rmi -f", "rmi --force", "prune -a"):
        assert forbidden not in text
    assert 'PROJECT_REPO="ghcr.io/rchau73/agentic-daytrade-lab"' in text


def test_the_dockerfile_labels_the_image_with_this_repo() -> None:
    """The label `deploy.sh` reads to know an untagged image is this project's."""
    text = (ROOT / "Dockerfile").read_text()
    final = text[text.rindex("FROM ") :]
    assert f'org.opencontainers.image.source="{SOURCE}"' in final
    assert f'PROJECT_SOURCE="{SOURCE}"' in DEPLOY.read_text()


def test_retention_gets_the_raw_flow_days_setting() -> None:
    retention = compose()["services"]["retention"]
    assert "ADL_RAW_FLOW_DAYS" in retention["environment"]


def test_a_strange_asset_is_refused(tmp_path: Path) -> None:
    code, _, calls = run_deploy(tmp_path, "up", ADL_ASSET="btc; rm -rf /")
    assert code == 2 and calls == []


# --- the candle recorder survives a restart: the day so far is kept -------------------------


def trade(time: datetime, price: float, seq: int) -> Trade:
    return Trade(time, price, 1.0, Side.BUY, seq=seq)


def stream(*trades: Trade) -> Any:
    async def live() -> AsyncIterator[Trade]:
        for t in trades:
            yield t

    return live


def at(minute: int, second: int) -> datetime:
    return datetime(2026, 12, 18, 12, minute, second, tzinfo=UTC)


def test_a_restarted_recorder_keeps_the_day_and_fills_the_gap(tmp_path: Path) -> None:
    """Given candles until 12:01 on disk (the recorder crashed), when it starts again at 12:01:50,
    then the earlier candles stay, the gap comes from the history and the day keeps growing."""
    store = CandleStore(tmp_path)
    before = [trade(at(0, 5), 100.0, 1), trade(at(0, 35), 101.0, 2), trade(at(1, 0), 1.0, 3)]
    store.write("BTC-PERPETUAL", build_candles(before, THIRTY_S, at(1, 0)))
    asked: list[datetime] = []

    def history(since: datetime) -> list[Trade]:
        asked.append(since)
        return [trade(at(1, 5), 102.0, 10), trade(at(1, 40), 103.0, 11)]

    live = stream(trade(at(1, 40), 103.0, 11), trade(at(2, 10), 104.0, 12), trade(at(2, 45), 1, 13))
    asyncio.run(record(store, "BTC-PERPETUAL", live, history, clock=lambda: at(1, 50)))

    assert asked == [at(1, 0)]
    candles = store.read("BTC-PERPETUAL", THIRTY_S, at(0, 0), at(5, 0))
    assert [(c.start, c.close) for c in candles] == [
        (at(0, 0), 100.0),
        (at(0, 30), 101.0),
        (at(1, 0), 102.0),
        (at(1, 30), 103.0),
        (at(2, 0), 104.0),
    ]
    assert candles[3].trades == 1  # the repeated trade 11 was counted once


def test_a_first_start_records_live_at_once(tmp_path: Path) -> None:
    def history(since: datetime) -> list[Trade]:
        raise AssertionError("nothing on disk: no history read")

    store = CandleStore(tmp_path)
    live = stream(trade(at(0, 5), 100.0, 1), trade(at(0, 35), 101.0, 2))
    asyncio.run(record(store, "BTC-PERPETUAL", live, history, clock=lambda: at(0, 1)))
    assert [c.start for c in store.read("BTC-PERPETUAL", THIRTY_S, at(0, 0), at(5, 0))] == [
        at(0, 0)
    ]


def test_an_unreadable_history_still_records_live(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    store.write("BTC-PERPETUAL", build_candles([trade(at(0, 5), 100.0, 1)], THIRTY_S, at(0, 30)))

    def history(since: datetime) -> list[Trade]:
        raise ConnectionError("down")

    live = stream(trade(at(3, 5), 105.0, 20), trade(at(3, 35), 106.0, 21))
    asyncio.run(record(store, "BTC-PERPETUAL", live, history, clock=lambda: at(3, 0)))
    starts = [c.start for c in store.read("BTC-PERPETUAL", THIRTY_S, at(0, 0), at(5, 0))]
    assert starts == [at(0, 0), at(3, 0)]


# --- the wall ranges at runtime (#139) --------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ("show",),
        ("set", "--normal", "0.15"),
        ("set", "--quiet", "0.1", "--normal", "0.2", "--high", "0.3"),
        ("reset",),
        ("set", "--side", "put", "--quiet", "0.15"),  # #166: one side
        ("reset", "--side", "call"),
        ("show", "--side", "put"),
    ],
)
def test_ranges_runs_in_the_walls_container_with_the_arguments_as_given(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    """Given the guard busy, `ranges` still runs: it only writes the file the walls recorder
    rereads each minute, so nothing restarts."""
    code, _, calls = run_deploy(tmp_path, "ranges", *args, guard=(1,), ADL_ASSET="BTC")
    assert code == 0
    execs = [c for c in calls if " exec " in c]
    assert execs == [
        "ADL_IMAGE_TAG=local ADL_ASSET=BTC docker compose -p adl-btc exec -T walls "
        f"adl-walls ranges {' '.join(args)}"
    ]
    assert guard_calls(calls) == [] and restarts(calls) == []


def test_ranges_refuses_when_the_walls_recorder_is_not_running(tmp_path: Path) -> None:
    code, out, calls = run_deploy(tmp_path, "ranges", "show", state="exited", ADL_ASSET="BTC")
    assert code == 1 and "walls recorder of stack adl-btc is not running" in out
    assert not any(" exec " in c for c in calls)


def test_the_usage_lists_ranges(tmp_path: Path) -> None:
    code, out, _ = run_deploy(tmp_path, "help", ADL_ASSET="BTC")
    assert code == 0
    assert "scripts/deploy.sh ranges set --normal 0.15 [--side put]" in out
    assert "ranges show|reset [--side call|put]" in out
    assert "Nothing restarts: no guard." in out
    assert not out.lstrip().startswith("set -euo")
    assert "set -euo pipefail" not in out


def test_status_and_the_guard_default_to_the_bot_s_journal_in_the_stack() -> None:
    """#135: `docker exec <bot> adl-bot status` with no arguments read the data volume's empty
    `data/journal` and said "no open trade"; the bot and the monitor now name both roots."""
    services = compose()["services"]
    for name in ("bot", "monitor"):
        env = services[name]["environment"]
        assert "ADL_DATA_ROOT=/app/data" in env and "ADL_JOURNAL_ROOT=/app/bot" in env, name


# --- the Settings page's write scope (#166) -------------------------------------------------


def _mounts(service: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """(source, target, writable) of each short-syntax volume."""
    out = []
    for item in service.get("volumes", []):  # the tunnel has none (ADR 0010)
        found = re.fullmatch(r"(.+?):(/[^:]*)(?::(ro|rw))?", item)  # the source may hold ":-"
        assert found, item
        source, target, mode = found.groups()
        out.append((source, target, mode != "ro"))
    return out


def test_the_monitor_writes_only_the_settings_and_the_cases_volumes() -> None:
    """The monitor mounts the data and the journal read only; its writable mounts are the
    `settings` volume, which the walls recorder mounts at the same place and reads each minute,
    and the `cases` volume (#203). The bot mounts `settings` read only (the defended levels'
    shadow thresholds, #178). No other service mounts it, and all three name it with
    ADL_SETTINGS_DIR."""
    services = compose()["services"]
    writable = [(src, dst) for src, dst, rw in _mounts(services["monitor"]) if rw]
    assert writable == [
        ("settings", "/app/settings"),
        ("cases", "/app/cases"),
        ("manual", "/app/manual"),  # #269: the manual commands only
    ]
    assert ("settings", "/app/settings", True) in _mounts(services["walls"])
    assert ("settings", "/app/settings", False) in _mounts(services["bot"])
    using = {name for name, s in services.items() if any(m[0] == "settings" for m in _mounts(s))}
    assert using == {"walls", "monitor", "bot"}
    assert "settings" in compose()["volumes"]
    for name in ("walls", "monitor", "bot"):
        env = services[name]["environment"]
        assert "ADL_SETTINGS_DIR=/app/settings" in env, name
    # the walls recorder still writes its rows into the data volume
    assert ("${ADL_DATA_DIR:-data}", "/app/data", True) in _mounts(services["walls"])


def test_the_manual_commands_go_from_the_monitor_to_the_bot_only() -> None:
    """#269: one writer. The monitor writes the owner's manual commands into the `manual`
    volume and never gets the trading key; the bot reads them (read only) and executes them;
    no other service mounts the volume. Both name it with ADL_MANUAL_DIR."""
    services = compose()["services"]
    using = {
        name: rw for name, s in services.items() for src, _, rw in _mounts(s) if src == "manual"
    }
    assert using == {"monitor": True, "bot": False}
    assert "manual" in compose()["volumes"]
    for name in ("monitor", "bot"):
        assert "ADL_MANUAL_DIR=/app/manual" in services[name]["environment"], name
    monitor_env = [item.split("=", 1)[0] for item in services["monitor"]["environment"]]
    assert not any(name in monitor_env for name in BOT_KEY if name != "DERIBIT_ENV")


def test_the_cases_volume_is_the_monitor_s_and_the_bot_never_sees_it() -> None:
    """#203: the owner's cases are written by the monitor only and read by the analyst only;
    the bot does not mount them at all, so a case can never change it."""
    services = compose()["services"]
    using = {
        name: rw
        for name, s in services.items()
        for src, dst, rw in _mounts(s)
        if src == "cases" and dst == "/app/cases"
    }
    assert using == {"monitor": True, "analyst": False}
    assert "cases" in compose()["volumes"]
    for name in ("monitor", "analyst"):
        assert "ADL_CASES_DIR=/app/cases" in services[name]["environment"], name
    research = [m for m in _mounts(services["analyst"]) if m[1] == "/app/research-data"]
    assert research == [("${ADL_RESEARCH_DATA_DIR:-./research-data}", "/app/research-data", False)]
    line = next(x for x in (ROOT / "Dockerfile").read_text().splitlines() if "mkdir -p" in x)
    assert line.count("/app/cases") == 2  # created and given to adl


def test_the_image_has_a_settings_folder_the_app_user_owns() -> None:
    """A new named volume starts with the image folder's owner: /app/settings is adl's."""
    text = (ROOT / "Dockerfile").read_text()
    [line] = [line for line in text.splitlines() if "mkdir -p" in line]
    assert "/app/settings" in line and "chown adl:adl" in line
    assert line.count("/app/settings") == 2  # created and given to adl


def test_every_third_party_module_the_package_imports_is_a_runtime_dependency() -> None:
    """The image installs only `dependencies` and the monitor extra: the analyst crashed on
    2026-12-20 because `analyst/case_study.py` imports numpy, then a dev-only dependency."""
    import ast
    import sys
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    declared = project["dependencies"] + project["optional-dependencies"]["monitor"]
    names = {d.split(">")[0].split("=")[0].split("[")[0].strip().lower() for d in declared}
    aliases = {"pydantic_settings": "pydantic-settings"}
    # The services' packages, at module level only: optional features import lazily inside a
    # function or a try (tracing, embeddings) and are not part of the image.
    services = ("analyst", "bot", "data", "execution", "monitor", "research", "shadow", "trading")
    missing = set()
    for path in (ROOT / "src" / "agentic_daytrade_lab").rglob("*.py"):
        if path.relative_to(ROOT / "src" / "agentic_daytrade_lab").parts[0] not in services:
            continue
        for node in ast.parse(path.read_text()).body:
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            for mod in mods:
                top = mod.split(".")[0]
                if top in sys.stdlib_module_names or top == "agentic_daytrade_lab":
                    continue
                dist = aliases.get(top, top.replace("_", "-")).lower()
                if dist not in names and top.lower() not in names:
                    missing.add((top, str(path.relative_to(ROOT))))
    allowed = {"nautilus_trader", "pandas", "langgraph", "fastapi", "uvicorn", "starlette"}
    assert sorted(m for m in missing if m[0] not in allowed) == []
