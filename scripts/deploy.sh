#!/usr/bin/env bash
# One bot's recorders and monitor in Docker (#35, #27): build or pull, start, health-check, print the state.
#
#   scripts/deploy.sh up                 build the image here and start (or update) the stack
#   scripts/deploy.sh up --tag <sha>     run an image CI pushed to GHCR instead (rollback: an older sha)
#   scripts/deploy.sh down               stop and remove the containers, the bot's too (volumes kept)
#   scripts/deploy.sh status             containers, health, and the age of each recorder's data
#   scripts/deploy.sh logs [service] [--follow]
#   scripts/deploy.sh start-bot          the OWNER ONLY: allow entries and start the bot (testnet)
#   scripts/deploy.sh stop-bot           no new entries; resting entries cancelled, stops kept
#   scripts/deploy.sh stop-bot --flatten the kill switch (C11): cancel, flatten, stay idle
#
# The bot's asset is ADL_ASSET (from the shell, else .env, else BTC); the stack is named after it
# (adl-btc), so a second asset is a second stack with its own data. ADL_DEPLOY_WAIT sets how many
# seconds `up` waits for the recorders to be healthy (default 120). `up` never starts the bot.
set -euo pipefail

SERVICES="recorder walls flow retention monitor books bot"
# The ones `up` waits for: flow reads the day's trades history first and can take many minutes.
MUST_BE_HEALTHY="recorder walls monitor"
IMAGE="${ADL_IMAGE:-ghcr.io/rchau73/agentic-daytrade-lab}"

usage() {
    sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
}

die() {
    echo "deploy.sh: $1" >&2
    exit "${2:-1}"
}

cd "$(dirname "$0")/.."

asset="${ADL_ASSET:-}"
if [ -z "$asset" ] && [ -f .env ]; then
    # Only this one line of .env is read; nothing from it is printed.
    asset="$(sed -n 's/^ADL_ASSET=//p' .env | tail -n 1 | tr -d "\"' \r")"
fi
asset="${asset:-BTC}"
case "$asset" in
    *[!A-Za-z0-9]*) die "ADL_ASSET must be letters and digits, got '$asset'" 2 ;;
esac
export ADL_ASSET="$asset"
project="adl-$(printf '%s' "$asset" | tr '[:upper:]' '[:lower:]')"

compose() {
    docker compose -p "$project" "$@"
}

# The bot's own command in a one-off container on its volume: it only writes the stop switch,
# so it works whether the bot is running or not (the running bot reads it within a second).
bot_switch() {
    compose --profile bot run --rm --no-deps -T bot \
        adl-bot --root /app/data --journal-root /app/bot "$@"
}

known_service() {
    case " $SERVICES " in
        *" $1 "*) return 0 ;;
        *) return 1 ;;
    esac
}

# "running healthy", "running starting", "restarting", "exited", "missing"...
state_of() {
    local id
    id="$(compose ps -q "$1" 2>/dev/null | head -n 1)"
    if [ -z "$id" ]; then
        echo "missing"
        return
    fi
    docker inspect -f '{{.State.Status}}{{if .State.Health}} {{.State.Health.Status}}{{end}}' "$id"
}

print_status() {
    compose ps
    echo
    local service
    for service in $SERVICES; do
        printf '%-10s %s\n' "$service" "$(state_of "$service")"
    done
    echo
    # The same checks Docker runs: what each recorder last wrote, and how long ago.
    local health="python -m agentic_daytrade_lab.data.health"
    compose exec -T recorder $health candles "$asset-PERPETUAL" 2>/dev/null || true
    compose exec -T walls $health walls "$asset" 2>/dev/null || true
    compose exec -T flow $health flow "$asset-PERPETUAL" 2>/dev/null || true
    echo "monitor: http://127.0.0.1:${ADL_MONITOR_PORT:-8000} (this machine only; no login yet)"
}

wait_healthy() {
    local wait="${ADL_DEPLOY_WAIT:-120}" waited=0 service state pending
    while :; do
        pending=""
        for service in $MUST_BE_HEALTHY; do
            state="$(state_of "$service")"
            case "$state" in
                "running healthy") ;;
                *unhealthy*) echo "deploy.sh: $service is unhealthy" >&2; return 1 ;;
                *) pending="$pending $service($state)" ;;
            esac
        done
        if [ -z "$pending" ]; then
            echo "healthy: $MUST_BE_HEALTHY"
            return 0
        fi
        if [ "$waited" -ge "$wait" ]; then
            echo "deploy.sh: not healthy after ${wait}s:$pending" >&2
            return 1
        fi
        sleep 5
        waited=$((waited + 5))
    done
}

command -v docker >/dev/null 2>&1 || die "docker is not installed or not on PATH"

cmd="${1:-}"
[ $# -gt 0 ] && shift

case "$cmd" in
    up)
        tag="${ADL_IMAGE_TAG:-}"
        while [ $# -gt 0 ]; do
            case "$1" in
                --tag)
                    [ $# -ge 2 ] && [ -n "$2" ] || die "--tag needs a value (a commit sha)" 2
                    tag="$2"
                    shift 2
                    ;;
                *) usage >&2; die "unknown option for up: $1" 2 ;;
            esac
        done
        if [ -n "$tag" ] && [ "$tag" != "local" ]; then
            export ADL_IMAGE_TAG="$tag"
            echo "pulling $IMAGE:$tag for stack $project"
            compose pull
            compose up -d --no-build --remove-orphans
        else
            export ADL_IMAGE_TAG=local
            echo "building $IMAGE:local for stack $project"
            compose build recorder
            compose up -d --no-build --remove-orphans
        fi
        status=0
        wait_healthy || status=1
        echo
        print_status
        exit "$status"
        ;;
    down)
        [ $# -eq 0 ] || die "down takes no arguments" 2
        compose --profile bot down
        echo "stack $project stopped; its data volume is kept"
        ;;
    start-bot)
        # Placing orders, even on testnet, is the owner's to start (docs/process.md).
        [ $# -eq 0 ] || die "start-bot takes no arguments" 2
        export ADL_IMAGE_TAG="${ADL_IMAGE_TAG:-local}"
        echo "starting the bot of stack $project on Deribit testnet: it places orders"
        bot_switch start
        compose --profile bot up -d --no-build bot
        echo "bot: $(state_of bot); its journal: scripts/deploy.sh logs bot --follow"
        ;;
    stop-bot)
        mode=()
        while [ $# -gt 0 ]; do
            case "$1" in
                --flatten) mode=(--flatten) ;;
                *) die "unknown option for stop-bot: $1" 2 ;;
            esac
            shift
        done
        export ADL_IMAGE_TAG="${ADL_IMAGE_TAG:-local}"
        bot_switch stop ${mode[@]+"${mode[@]}"}
        if [ ${#mode[@]} -eq 0 ]; then
            echo "bot: no new entries; resting entries cancelled, the position keeps its stops"
        else
            echo "bot: kill switch: cancelling, flattening, then idle"
        fi
        ;;
    status)
        [ $# -eq 0 ] || die "status takes no arguments" 2
        print_status
        ;;
    logs)
        args=(--tail 200)
        services=()
        while [ $# -gt 0 ]; do
            case "$1" in
                -f | --follow) args+=(--follow) ;;
                *)
                    known_service "$1" || die "unknown service '$1' (one of: $SERVICES)" 2
                    services+=("$1")
                    ;;
            esac
            shift
        done
        compose logs "${args[@]}" ${services[@]+"${services[@]}"}
        ;;
    -h | --help | help)
        usage
        ;;
    *)
        usage >&2
        if [ -n "$cmd" ]; then die "unknown command '$cmd'" 2; fi
        exit 2
        ;;
esac
