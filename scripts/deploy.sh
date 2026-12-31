#!/usr/bin/env bash
# One bot's recorders and monitor in Docker (#35, #27): build or pull, start, health-check, print the state.
#
#   scripts/deploy.sh up                 build the image here, then (guard quiet) start or update the stack
#   scripts/deploy.sh up --tag <sha>     run an image CI pushed to GHCR instead (rollback: an older sha)
#   scripts/deploy.sh up --wait          when the guard says busy, retry every 30 s for up to 30 min
#   scripts/deploy.sh up --force         restart even when busy (a warning is printed)
#   scripts/deploy.sh rollback [--wait|--force]  run the image before the last deploy (rollback-1)
#   scripts/deploy.sh mark-stable <name> keep the image the stack runs as :stable-<name>, never pruned
#   scripts/deploy.sh up --tag stable-<name> --force  go back to a kept stable image (no build, no pull)
#   scripts/deploy.sh build              build the image only (allowed while busy: nothing restarts)
#   scripts/deploy.sh guard              adl-guard in the stack: exit 0 quiet, 1 busy (a wall, an order in flight)
#   scripts/deploy.sh down               stop and remove the containers, the bot's too (volumes kept)
#   scripts/deploy.sh status             containers, health, image ids (an old one flagged), data age
#   scripts/deploy.sh logs [service] [--follow]
#   scripts/deploy.sh start-bot          allow entries and start the bot (testnet; the owner or the PM, docs/process.md);
#                                        exit 1, Auto left paused, when the owner paused it from the monitor (#373)
#   scripts/deploy.sh start-bot --owner  the owner's own override: lifts the owner's pause too (never the PM)
#   scripts/deploy.sh start-tvhook       start the TradingView receiver and its tunnel (ADR 0010)
#   scripts/deploy.sh stop-tvhook        stop them
#   scripts/deploy.sh stop-bot           no new entries; resting entries cancelled, stops kept (an owner's pause stays the owner's)
#   scripts/deploy.sh stop-bot --flatten the kill switch (C11): cancel, flatten, stay idle
#   scripts/deploy.sh ranges show|reset [--side call|put]  the wall ranges' widths, their source
#   scripts/deploy.sh ranges set --normal 0.15 [--side put]  change them: the recorder's next minute
#
# The bot's asset is ADL_ASSET (from the shell, else .env, else BTC); the stack is named after it
# (adl-btc), so a second asset is a second stack with its own data. ADL_DEPLOY_WAIT sets how many
# seconds `up` waits for the recorders to be healthy (default 120). `up` never starts a stopped
# bot; a running bot is recreated on the new image with the rest (#133).
# Before `up` restarts a running stack it asks adl-guard (#124): busy near any ranked wall range
# (#164), while the bot has an order request in flight, or when the data is stale; then it
# refuses. A wall does not count while the bot is paused or stopped and flat (no trade open, no
# order in flight): the owner, 2026-12-30. A trade open no longer holds it (#393): the bot resumes it from the journal and the
# exchange, and its start line journals how long it was down.
# A stack that is down has nothing at risk: quiet. ADL_GUARD_EVERY / ADL_GUARD_MAX_WAIT (seconds,
# 30 / 1800) set the --wait loop.
# `ranges` (#139, #166) runs adl-walls in the walls container; it writes the settings volume, which
# the recorder rereads each minute (also the monitor's Settings page). Nothing restarts: no guard.
# Images (#240): once `up` has started the new image, the one the stack ran before is tagged
# rollback-1 (the old rollback-1 becomes rollback-2); once the stack is healthy, this project's
# older images are removed. :local, :rollback-1, :rollback-2 and the image running stay. Only
# this project's images are ever removed (repository ghcr.io/rchau73/agentic-daytrade-lab, or an
# untagged image whose org.opencontainers.image.source label is this repo), one by one, never
# forced: another project's images on this machine are never touched. `rollback` runs rollback-1
# (no build, no pull, the same guard) and removes nothing.
set -euo pipefail

SERVICES="recorder walls flow xmarkets retention monitor books bot"
# The ones `up` waits for: flow reads the day's trades history first and can take many minutes.
MUST_BE_HEALTHY="recorder walls monitor"
IMAGE="${ADL_IMAGE:-ghcr.io/rchau73/agentic-daytrade-lab}"
# This project's images and nothing else (#240): the repository, and the Dockerfile's label for an
# image that lost its tag. Fixed here, never from the environment.
PROJECT_REPO="ghcr.io/rchau73/agentic-daytrade-lab"
PROJECT_SOURCE="https://github.com/rchau73/agentic-daytrade-lab"
SOURCE_LABEL="org.opencontainers.image.source"

usage() {
    sed -n '2,42p' "$0" | sed 's/^# \{0,1\}//'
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
    # The cross-asset bars (#328): every symbol's newest 1-minute bar.
    compose exec -T xmarkets $health xmarkets all 2>/dev/null || true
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

# --- images: rollback tags and pruning (#240) -------------------------------------------------

# The id ("sha256:...") an image reference names, or "" when there is no such image.
image_id() {
    docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true
}

# The id of the image the stack runs now (its recorder), else the one :local names.
stack_image() {
    local id running=""
    id="$(container_of recorder)"
    if [ -n "$id" ]; then
        running="$(docker inspect -f '{{.Image}}' "$id" 2>/dev/null || true)"
    fi
    if [ -n "$running" ]; then
        printf '%s' "$running"
    else
        image_id "$PROJECT_REPO:local"
    fi
}

# Was this untagged image built from this repo's Dockerfile? Its label says so; no label, or
# another project's, is a no.
built_here() {
    local source
    source="$(docker image inspect -f "{{index .Config.Labels \"$SOURCE_LABEL\"}}" "$1" 2>/dev/null || true)"
    [ "$source" = "$PROJECT_SOURCE" ]
}

# The previous image becomes rollback-1, the old rollback-1 rollback-2 (the old rollback-2 is left
# untagged, and pruned). Nothing when the image did not change.
rotate_rollback() {
    local previous="$1" current="$2" rollback1
    if [ -z "$previous" ] || [ "$previous" = "$current" ]; then
        return 0
    fi
    rollback1="$(image_id "$PROJECT_REPO:rollback-1")"
    if [ "$rollback1" = "$previous" ]; then
        return 0
    fi
    if [ -n "$rollback1" ]; then
        docker tag "$rollback1" "$PROJECT_REPO:rollback-2"
    fi
    docker tag "$previous" "$PROJECT_REPO:rollback-1"
    echo "rollback-1: $(short_id "$previous") (the image before this deploy; scripts/deploy.sh rollback)"
}

# Reads `docker images` rows "ID REPOSITORY TAG" on stdin and prints what to remove, one a line:
# "repository:tag" for a tagged image of this project, the id for an untagged one. Arguments: the
# ids to keep, then "--", then the tags to keep. A row is this project's only when its repository
# is PROJECT_REPO exactly, or it is untagged ("<none>") and `built_here` says so; anything else
# (another project's image, a base image) is never printed.
select_prunable() {
    local keep_ids=" " keep_tags=" " id repo tag
    while [ $# -gt 0 ] && [ "$1" != "--" ]; do
        keep_ids="$keep_ids$1 "
        shift
    done
    [ $# -gt 0 ] && shift
    while [ $# -gt 0 ]; do
        keep_tags="$keep_tags$1 "
        shift
    done
    while read -r id repo tag _; do
        [ -n "$id" ] || continue
        case "$keep_ids" in *" $id "*) continue ;; esac
        if [ "$repo" = "$PROJECT_REPO" ]; then
            case "$keep_tags" in *" $tag "*) continue ;; esac
            case "$tag" in stable-*) continue ;; esac  # the owner's rollback points (mark-stable)
            if [ "$tag" = "<none>" ]; then
                printf '%s\n' "$id"
            else
                printf '%s\n' "$repo:$tag"
            fi
        elif [ "$repo" = "<none>" ] && built_here "$id"; then
            printf '%s\n' "$id"
        fi
    done
}

# Remove this project's images older than the ones kept: :local, :rollback-1, :rollback-2, the
# tag the stack runs and the image it runs. `docker rmi` without --force: an image a container
# (of any stack) still uses is refused by Docker, and kept.
prune_old_images() {
    local running="$1" keep=() tag ref removed=0
    for tag in local rollback-1 rollback-2 "$ADL_IMAGE_TAG"; do
        keep+=("$(image_id "$PROJECT_REPO:$tag")")
    done
    keep+=("$running")
    while read -r ref; do
        [ -n "$ref" ] || continue
        if docker rmi "$ref" >/dev/null 2>&1; then
            echo "removed old image $ref"
            removed=$((removed + 1))
        else
            echo "kept $ref (in use, or already gone)"
        fi
    done < <(docker images --no-trunc --format '{{.ID}} {{.Repository}} {{.Tag}}' \
        | select_prunable "${keep[@]}" -- local rollback-1 rollback-2 "$ADL_IMAGE_TAG")
    echo "images: kept :local, :rollback-1, :rollback-2; removed $removed older image(s) of this project"
}

command -v docker >/dev/null 2>&1 || die "docker is not installed or not on PATH"

cmd="${1:-}"
[ $# -gt 0 ] && shift

case "$cmd" in
    up | rollback)
        tag="${ADL_IMAGE_TAG:-}"
        wait_quiet=0
        force=0
        while [ $# -gt 0 ]; do
            case "$1" in
                --tag)
                    [ "$cmd" = up ] || die "rollback takes no --tag: it runs rollback-1" 2
                    [ $# -ge 2 ] && [ -n "$2" ] || die "--tag needs a value (a commit sha)" 2
                    tag="$2"
                    shift 2
                    ;;
                --wait) wait_quiet=1; shift ;;
                --force) force=1; shift ;;
                *) usage >&2; die "unknown option for $cmd: $1" 2 ;;
            esac
        done
        # The image the stack runs before this deploy: rollback-1 once the new one runs (#240).
        # Read before the build, which moves :local to the new image.
        previous=""
        if [ "$cmd" = up ]; then
            previous="$(stack_image)"
        fi
        if [ "$cmd" = rollback ]; then
            [ "$IMAGE" = "$PROJECT_REPO" ] || die "rollback works on $PROJECT_REPO only (ADL_IMAGE is $IMAGE)" 2
            [ -n "$(image_id "$PROJECT_REPO:rollback-1")" ] \
                || die "no $PROJECT_REPO:rollback-1 image here: nothing to roll back to"
            export ADL_IMAGE_TAG=rollback-1
            echo "rolling stack $project back to $IMAGE:rollback-1 ($(short_id "$(image_id "$PROJECT_REPO:rollback-1")"))"
        elif [ -n "$tag" ] && [ "$tag" != "local" ]; then
            export ADL_IMAGE_TAG="$tag"
            if [[ "$tag" == stable-* ]] && [ -n "$(image_id "$IMAGE:$tag")" ]; then
                # a stable image kept here (mark-stable): nothing to pull or build
                echo "using the kept image $IMAGE:$tag for stack $project"
            else
                echo "pulling $IMAGE:$tag for stack $project"
                compose pull
            fi
        else
            export ADL_IMAGE_TAG=local
            echo "building $IMAGE:local for stack $project"
            compose build recorder
        fi
        # The build or pull may run while busy; the restart may not (#124).
        guard_before_restart "$wait_quiet" "$force"
        # A running bot follows the deploy (#133): left alone it keeps the old image and can crash
        # on what the new one writes; a trade open is resumed (#393). A stopped bot
        # stays stopped (only start-bot starts it: the owner, or the PM after its own deploy).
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
        # The TradingView receiver follows too (ADR 0010), when it runs.
        if [ -n "$(compose --profile tvhook ps -q --status running tvhook 2>/dev/null)" ]; then
            echo "recreating the TradingView receiver on the new image"
            compose --profile tvhook up -d --no-build --no-deps tvhook
        fi
        # The images (#240), this project's only: a rollback changes no tag and removes nothing.
        current="$(image_id "$IMAGE:$ADL_IMAGE_TAG")"
        manage_images=0
        if [ "$cmd" = up ] && [ "$IMAGE" = "$PROJECT_REPO" ]; then
            manage_images=1
            rotate_rollback "$previous" "$current"
        fi
        status=0
        wait_healthy || status=1
        if [ "$status" = 0 ] && [ "$manage_images" = 1 ]; then
            prune_old_images "$current"
        elif [ "$status" != 0 ] && [ "$manage_images" = 1 ]; then
            echo "deploy.sh: not healthy: no image removed; scripts/deploy.sh rollback runs rollback-1" >&2
        fi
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
    start-tvhook)
        # The TradingView receiver and its tunnel (ADR 0010): .env needs ADL_TV_WEBHOOK_TOKEN and
        # ADL_CLOUDFLARE_TUNNEL_TOKEN (docs/operations/tradingview-webhook.md). Places no order.
        [ $# -eq 0 ] || die "start-tvhook takes no arguments" 2
        export ADL_IMAGE_TAG="${ADL_IMAGE_TAG:-local}"
        compose --profile tvhook up -d --no-build tvhook tunnel
        ;;
    stop-tvhook)
        [ $# -eq 0 ] || die "stop-tvhook takes no arguments" 2
        compose --profile tvhook stop tunnel tvhook
        ;;
    start-bot)
        # Placing orders on testnet: the owner, or the PM restoring the bot after a deploy (docs/process.md).
        # A pause the owner set from the monitor stays until the owner lifts it (#373): `adl-bot
        # start` refuses it (exit 1) and nothing starts; `--owner` is the owner's own override.
        owner=()
        while [ $# -gt 0 ]; do
            case "$1" in
                --owner) owner=(--owner) ;;
                *) die "unknown option for start-bot: $1" 2 ;;
            esac
            shift
        done
        export ADL_IMAGE_TAG="${ADL_IMAGE_TAG:-local}"
        if ! bot_switch start ${owner[@]+"${owner[@]}"}; then
            echo "deploy.sh: start-bot refused: Auto stays paused; the bot was not started" >&2
            exit 1
        fi
        echo "starting the bot of stack $project on Deribit testnet: it places orders"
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
    mark-stable)
        # Tag the image the stack runs as :stable-<name>: a rollback point the image pruning keeps
        # (the owner, 2026-12-28, with the git tag stable-<name>). Restarts nothing.
        [ $# -eq 1 ] || die "mark-stable takes one name, e.g. 2026-12-28" 2
        [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "a name of letters, digits, '.', '_' or '-'" 2
        running="$(stack_image)"
        [ -n "$running" ] || die "no image runs the stack here: nothing to mark"
        docker tag "$running" "$PROJECT_REPO:stable-$1"
        echo "kept $(short_id "$running") as $PROJECT_REPO:stable-$1 (go back: scripts/deploy.sh up --tag stable-$1 --force)"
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
