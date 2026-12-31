#!/usr/bin/env bash
# The coding benchmark (adl-bench, ADR 0005) only at night, at the lowest priority (#124).
#
#   scripts/bench-night.sh run         run what is left, between 01:00 and 06:00 BRT (04:00-09:00 UTC)
#   scripts/bench-night.sh install     schedule it: a launchd user agent that starts `run` every hour
#   scripts/bench-night.sh uninstall   remove the schedule
#
# `run` does nothing outside the window. Inside it, it starts adl-bench under `nice -n 19` in its
# own process group, asks the guard every 30 s and pauses the whole group (SIGSTOP) while the
# guard says busy (the price at a wall range unless the bot is paused and flat, an order in
# flight, stale data), continuing it (SIGCONT) when quiet. At 06:00 BRT it stops the group; the next night resumes from runs.jsonl
# (`adl-bench --skip-done`: the pairs already recorded are not run again). At the end the Ollama
# model is unloaded (`ollama stop`). One `run` at a time (a lock in the output folder).
#
# The issues and options come from the environment, else from .adl/bench/night.conf (lines
# ISSUES="53 57", OPTIONS="aider-gemini aider-ollama" and GUIDES="agents none"), else the ten
# issues and two options below, with adl-bench's default guides (agents). ADL_GUARD_CMD is the guard (default: scripts/deploy.sh guard, which says quiet when the
# stack is down); ADL_BENCH_CMD the benchmark (default .venv/bin/adl-bench); ADL_BENCH_OUT its
# folder (default .adl/bench); ADL_BENCH_EVERY the guard's period (default 30 s).
set -euo pipefail

DEFAULT_ISSUES="53 57 56 79 99 84 50 25 72 60"
DEFAULT_OPTIONS="aider-gemini aider-ollama"
START_UTC=4 # 01:00 BRT
END_UTC=9   # 06:00 BRT
LABEL="com.github.rchau73.adl-bench-night"

cd "$(dirname "$0")/.."
repo="$(pwd)"

log() {
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') bench-night: $*"
}

usage() {
    sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'
}

# 0 inside 04:00-09:00 UTC (01:00-06:00 BRT).
in_window() {
    local hour
    hour="$(date -u +%H)"
    hour=$((10#$hour))
    [ "$hour" -ge "$START_UTC" ] && [ "$hour" -lt "$END_UTC" ]
}

# One setting from the environment, else the config file (KEY="..." lines, never sourced), else
# the default.
setting() {
    local key="$1" default="$2" env_value="$3" conf="${ADL_BENCH_CONFIG:-$repo/.adl/bench/night.conf}"
    local value=""
    if [ -n "$env_value" ]; then
        value="$env_value"
    elif [ -f "$conf" ]; then
        value="$(sed -n "s/^$key=//p" "$conf" | tail -n 1 | tr -d "\"'\r")"
    fi
    echo "${value:-$default}"
}

guard() {
    local cmd="${ADL_GUARD_CMD:-$repo/scripts/deploy.sh guard}"
    # Word splitting on purpose: the command and its arguments.
    # shellcheck disable=SC2086
    $cmd
}

unload_ollama() {
    case " $options " in *" aider-ollama "*) ;; *) return 0 ;; esac
    command -v ollama >/dev/null 2>&1 || return 0
    local models="${ADL_BENCH_OLLAMA_MODEL:-}" model
    if [ -z "$models" ]; then
        models="$(ollama ps 2>/dev/null | awk 'NR > 1 { print $1 }')"
    fi
    for model in $models; do
        ollama stop "$model" && log "ollama: $model unloaded" || true
    done
}

# Stop the whole group (the bench, Aider, pytest): continue it first so it can see the TERM.
stop_group() {
    local pid="$1" _
    kill -CONT -- "-$pid" 2>/dev/null || true
    kill -TERM -- "-$pid" 2>/dev/null || true
    for _ in $(seq 1 30); do
        kill -0 "$pid" 2>/dev/null || return 0
        sleep 1
    done
    kill -KILL -- "-$pid" 2>/dev/null || true
}

run_night() {
    if ! in_window; then
        log "outside 01:00-06:00 BRT: nothing to do"
        return 0
    fi
    local issues options guides out bench every args lock pid="" paused=0 reasons status=0 issue
    local option guide
    issues="$(setting ISSUES "$DEFAULT_ISSUES" "${ADL_BENCH_ISSUES:-}")"
    options="$(setting OPTIONS "$DEFAULT_OPTIONS" "${ADL_BENCH_OPTIONS:-}")"
    guides="$(setting GUIDES "" "${ADL_BENCH_GUIDES:-}")"
    out="${ADL_BENCH_OUT:-.adl/bench}"
    every="${ADL_BENCH_EVERY:-30}"
    bench="${ADL_BENCH_CMD:-}"
    if [ -z "$bench" ]; then
        bench="adl-bench"
        [ -x .venv/bin/adl-bench ] && bench=".venv/bin/adl-bench"
    fi
    args=(--skip-done --out "$out")
    for issue in $issues; do args+=(--issue "$issue"); done
    for option in $options; do args+=(--option "$option"); done
    for guide in $guides; do args+=(--guides "$guide"); done

    mkdir -p "$out"
    lock="$out/night.lock"
    if ! mkdir "$lock" 2>/dev/null; then
        log "another run holds $lock: nothing to do"
        return 0
    fi
    # shellcheck disable=SC2064
    trap "rmdir '$lock' 2>/dev/null || true" EXIT

    set -m # job control: the bench gets its own process group, paused and stopped as one
    while :; do
        if ! in_window; then
            if [ -n "$pid" ]; then
                log "06:00 BRT: stopping the bench; the next night resumes from runs.jsonl"
                stop_group "$pid"
                wait "$pid" 2>/dev/null || true
                pid=""
            fi
            break
        fi
        if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
            wait "$pid" || status=$?
            pid=""
            log "the bench ended (exit $status)"
            break
        fi
        if reasons="$(guard 2>&1)"; then
            if [ -z "$pid" ]; then
                log "guard quiet: starting $bench ${args[*]}"
                nice -n 19 "$bench" "${args[@]}" &
                pid=$!
            elif [ "$paused" = 1 ]; then
                kill -CONT -- "-$pid" 2>/dev/null || true
                paused=0
                log "guard quiet: bench continued"
            fi
        else
            if [ -n "$pid" ] && [ "$paused" = 0 ]; then
                kill -STOP -- "-$pid" 2>/dev/null || true
                paused=1
                log "guard busy: bench paused: ${reasons//$'\n'/; }"
            elif [ -z "$pid" ]; then
                log "guard busy: not starting yet: ${reasons//$'\n'/; }"
            fi
        fi
        sleep "$every"
    done
    unload_ollama
    return "$status"
}

install_agent() {
    local template="$repo/scripts/launchd/$LABEL.plist"
    local target="$HOME/Library/LaunchAgents/$LABEL.plist"
    mkdir -p "$HOME/Library/LaunchAgents" "$repo/.adl/bench"
    # The repo's path and this shell's PATH (docker, gh, git, aider, ollama) go into the copy.
    sed -e "s|__REPO__|$repo|g" -e "s|__PATH__|$PATH|g" "$template" >"$target"
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$target"
    echo "installed $target: every hour; it runs only 01:00-06:00 BRT; log $repo/.adl/bench/night.log"
}

uninstall_agent() {
    local target="$HOME/Library/LaunchAgents/$LABEL.plist"
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$target"
    echo "removed $target"
}

options=""
case "${1:-}" in
    run) run_night ;;
    install) install_agent ;;
    uninstall) uninstall_agent ;;
    -h | --help | help) usage ;;
    *)
        usage >&2
        exit 2
        ;;
esac
