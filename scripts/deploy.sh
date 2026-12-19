#!/usr/bin/env bash
# One bot's recorders and monitor in Docker (#35, #27): build or pull, start, health-check, print the state.
#
#   scripts/deploy.sh up                 build the image here, then (guard quiet) start or update the stack
#   scripts/deploy.sh up --tag <sha>     run an image CI pushed to GHCR instead (rollback: an older sha)
#   scripts/deploy.sh up --wait          when the guard says busy, retry every 30 s for up to 30 min
#   scripts/deploy.sh up --force         restart even when busy (a warning is printed)
#   scripts/deploy.sh build              build the image only (allowed while busy: nothing restarts)
#   scripts/deploy.sh guard              adl-guard in the stack: exit 0 quiet, 1 busy (a wall, a trade)
#   scripts/deploy.sh down               stop and remove the containers, the bot's too (volumes kept)
#   scripts/deploy.sh status             containers, health, image ids (an old one flagged), data age
#   scripts/deploy.sh logs [service] [--follow]
#   scripts/deploy.sh start-bot          the OWNER ONLY: allow entries and start the bot (testnet)
#   scripts/deploy.sh stop-bot           no new entries; resting entries cancelled, stops kept
#   scripts/deploy.sh stop-bot --flatten the kill switch (C11): cancel, flatten, stay idle
#   scripts/deploy.sh ranges show|reset [--side call|put]  the wall ranges' widths, their source
#   scripts/deploy.sh ranges set --normal 0.15 [--side put]  change them: the recorder's next minute
#
# The bot's asset is ADL_ASSET (from the shell, else .env, else BTC); the stack is named after it
# (adl-btc), so a second asset is a second stack with its own data. ADL_DEPLOY_WAIT sets how many
# seconds `up` waits for the recorders to be healthy (default 120). `up` never starts a stopped
# bot; a running bot is recreated on the new image with the rest (#133).
# Before `up` restarts a running stack it asks adl-guard (#124): busy when the price is within one
# range width of a main wall range, the bot has a trade open or the data is stale; then it refuses.
# A stack that is down has nothing at risk: quiet. ADL_GUARD_EVERY / ADL_GUARD_MAX_WAIT (seconds,
# 30 / 1800) set the --wait loop.
# `ranges` (#139, #166) runs adl-walls in the walls container; it writes the settings volume, which
# the recorder rereads each minute (also the monitor's Settings page). Nothing restarts: no guard.
set -euo pipefail

SERVICES="recorder walls flow retention monitor books bot"
# The ones `up` waits for: flow reads the day's trades history first and can take many minutes.
MUST_BE_HEALTHY="recorder walls monitor"
IMAGE="${ADL_IMAGE:-ghcr.io/rchau73/agentic-daytrade-lab}"

usage() {
    sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'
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

# The id of a service's container ("" when there is none); the bot's profile is named so the bot
# counts too (naming it starts nothing).
container_of() {
    compose --profile bot ps -q "$1" 2>/dev/null | head -n 1
}

# "running healthy", "running starting", "restarting", "exited", "missing"...
state_of() {
    local id
    id="$(container_of "$1")"
    if [ -z "$id" ]; then
        echo "missing"
        return
    fi
    docker inspect -f '{{.State.Status}}{{if .State.Health}} {{.State.Health.Status}}{{end}}' "$id"
}

short_id() {
    local id="${1#sha256:}"
    printf '%s' "${id:0:12}"
}

# The image a service's container runs, and "OLD IMAGE" when its tag (ghcr...:local, or the --tag
# sha) now names a newer one: the container was not recreated after the last build or pull (#133).
image_of() {
    local id running ref current
    id="$(container_of "$1")"
    [ -n "$id" ] || return 0
    running="$(docker inspect -f '{{.Image}}' "$id" 2>/dev/null || true)"
    ref="$(docker inspect -f '{{.Config.Image}}' "$id" 2>/dev/null || true)"
    [ -n "$running" ] || return 0
    printf 'image %s' "$(short_id "$running")"
    current="$(docker image inspect -f '{{.Id}}' "$ref" 2>/dev/null || true)"
    if [ -n "$current" ] && [ "$current" != "$running" ]; then
        printf '  OLD IMAGE: %s is now %s' "$ref" "$(short_id "$current")"
    fi
}

print_status() {
    compose ps
    echo
    local service
    for service in $SERVICES; do
        printf '%-10s %-18s %s\n' "$service" "$(state_of "$service")" "$(image_of "$service")"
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

# Is the bot's container running? `up` then recreates it on the new image (#133).
bot_running() {
    [ -n "$(compose --profile bot ps -q --status running bot 2>/dev/null)" ]
}

# Is any container of the stack running (the bot's too)? None: nothing is at risk.
stack_running() {
    [ -n "$(compose --profile bot ps -q --status running 2>/dev/null)" ]
}

# adl-guard on the stack's own data, read only: in the running monitor (its data and journal
# mounts are read only), else, or when the running image predates the guard, in a one-off
# container of the image just built or pulled, with the monitor's mounts. Prints the reasons;
# returns 0 quiet, 1 busy (anything else the guard cannot run: busy, it cannot tell).
GUARD_ARGS=(adl-guard --root /app/data --journal-root /app/bot)
guard_once() {
    local rc=0
    if ! stack_running; then
        echo "quiet: stack $project is down, nothing at risk"
        return 0
    fi
    if [[ "$(state_of monitor)" == running* ]]; then
        compose exec -T monitor "${GUARD_ARGS[@]}" || rc=$?
    else
        rc=127
    fi
    if [ "$rc" -eq 126 ] || [ "$rc" -eq 127 ]; then
        rc=0
        compose run --rm --no-deps -T monitor "${GUARD_ARGS[@]}" || rc=$?
    fi
    case "$rc" in
        0 | 1) return "$rc" ;;
        *) echo "busy: the guard could not run (exit $rc), cannot tell"; return 1 ;;
    esac
}

# Before a restart: quiet, or --wait until quiet, or --force past it.
guard_before_restart() {
    local wait="$1" force="$2" every="${ADL_GUARD_EVERY:-30}" max="${ADL_GUARD_MAX_WAIT:-1800}"
    local waited=0 out
    while :; do
        if out="$(guard_once)"; then
            echo "$out"
            return 0
        fi
        echo "$out"
        if [ "$force" = 1 ]; then
            echo "deploy.sh: WARNING: --force: restarting while busy (the guard's reasons above)" >&2
            return 0
        fi
        if [ "$wait" != 1 ]; then
            die "refused, nothing restarted: rerun with --wait, or --force to override" 1
        fi
        if [ "$waited" -ge "$max" ]; then
            die "still busy after ${waited}s; nothing restarted" 1
        fi
        echo "waiting ${every}s for the guard to be quiet (${waited}s of ${max}s)"
        sleep "$every"
        waited=$((waited + every))
    done
}

command -v docker >/dev/null 2>&1 || die "docker is not installed or not on PATH"

cmd="${1:-}"
[ $# -gt 0 ] && shift

case "$cmd" in
    up)
        tag="${ADL_IMAGE_TAG:-}"
        wait_quiet=0
        force=0
        while [ $# -gt 0 ]; do
            case "$1" in
                --tag)
                    [ $# -ge 2 ] && [ -n "$2" ] || die "--tag needs a value (a commit sha)" 2
                    tag="$2"
                    shift 2
                    ;;
                --wait) wait_quiet=1; shift ;;
                --force) force=1; shift ;;
                *) usage >&2; die "unknown option for up: $1" 2 ;;
            esac
        done
        if [ -n "$tag" ] && [ "$tag" != "local" ]; then
            export ADL_IMAGE_TAG="$tag"
            echo "pulling $IMAGE:$tag for stack $project"
            compose pull
        else
            export ADL_IMAGE_TAG=local
            echo "building $IMAGE:local for stack $project"
            compose build recorder
        fi
        # The build or pull may run while busy; the restart may not (#124).
        guard_before_restart "$wait_quiet" "$force"
        # A running bot follows the deploy (#133): left alone it keeps the old image and can crash
        # on what the new one writes. The guard refused while it had a trade open; a stopped bot
        # stays stopped (only the owner's start-bot starts it).
        bot_follows=0
        if bot_running; then
            bot_follows=1
            if [ "$force" = 1 ]; then
                echo "deploy.sh: --force: the bot restarts on the new image and resumes its trade from the journal and the exchange" >&2
            fi
        fi
        compose up -d --no-build --remove-orphans
        if [ "$bot_follows" = 1 ]; then
            echo "recreating the running bot on the new image"
            compose --profile bot up -d --no-build --no-deps bot
        fi
        status=0
        wait_healthy || status=1
        echo
        print_status
        exit "$status"
        ;;
    build)
        [ $# -eq 0 ] || die "build takes no arguments" 2
        export ADL_IMAGE_TAG=local
        echo "building $IMAGE:local for stack $project (nothing restarts)"
        compose build recorder
        ;;
    guard)
        [ $# -eq 0 ] || die "guard takes no arguments" 2
        export ADL_IMAGE_TAG="${ADL_IMAGE_TAG:-local}"
        guard_once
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
    ranges)
        # The arguments go to `adl-walls ranges` as they are; it validates them (exit 2 refused).
        export ADL_IMAGE_TAG="${ADL_IMAGE_TAG:-local}"
        [[ "$(state_of walls)" == running* ]] \
            || die "the walls recorder of stack $project is not running: scripts/deploy.sh up first"
        compose exec -T walls adl-walls ranges "$@"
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
