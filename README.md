# agentic-daytrade-lab

[![ci](https://github.com/rchau73/agentic-daytrade-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/rchau73/agentic-daytrade-lab/actions/workflows/ci.yml)

An **agentic AI SDLC** — LangGraph agents that triage, plan, review and escalate — building a **rules-and-evidence crypto day-trading system** for Deribit, whose parameters are learned from data (**PyTorch**, **MLflow**) and improved by an agent loop grounded in **RAG** over its own trade journal.

> Status: **orchestrator milestone 1 + product requirements.** The trading system is specified in [docs/product/PRD.md](docs/product/PRD.md); the agents build it story by story.

## The trading system (PRD v3)

- Trades the **0DTE options put/call wall ranges**: wall to wall in positive gamma, conservative on buys in negative gamma.
- Decides on **5-minute** candle closes, enters on **30-second** candles in up to five tranches, every tranche confirmed by **order flow**; exits in five steps, the last a trailing runner.
- Three tiers of rules: a **constitution** that never breaks (day budget, loss limits, out of macro releases, a daily close for the books but not the positions), the owner's **playbook**, and **parameters** that models calibrate and an agent loop improves — champion vs challenger, the owner approving.

## The agentic SDLC

```mermaid
flowchart LR
    E[GitHub event] --> R{kind}
    R -- issue opened --> T[Triage<br/>light tier]
    R -- CI failed / merge conflict --> G
    T --> G[Policy gate<br/>rules, no model]
    G -- trading parameter / policy --> H[Escalate to a person<br/>interrupt]
    G --> P[Plan<br/>heavy tier]
    P -- valid & confident --> V[Review<br/>rules, then light tier]
    P -- bad answer --> P
    V -- approved --> D[Done]
    V -- rejected, with reasons --> P
    V -- defers to people --> H
    P -- out of attempts --> H
    H -- answer --> D
```

- **Free LLMs routed by tier** ([ADR 0004](docs/adr/0004-llm-providers-ollama-groq-gemini.md), [ADR 0011](docs/adr/0011-free-tier-providers-only.md)): local Ollama for frequent light work, Gemini's free tier for heavy work with Ollama as the fallback; free tiers only.
- **Two kinds of retry** and **human-in-the-loop** pauses with durable SQLite checkpoints ([ADR 0003](docs/adr/0003-langgraph-for-orchestration.md)).
- **Run controls** ([process](docs/process.md#run-controls-32)): a WIP limit on the board, token budgets per run, per UTC day and per provider, a scheduler, optional Langfuse traces.
- **Rules before model judgement** ([ADR 0006](docs/adr/0006-rules-before-model-judgement.md)): a change to a trading parameter goes to a person, whatever a model's confidence.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
brew install ollama && ollama serve &
ollama pull qwen2.5-coder:7b
cp .env.example .env            # optional: free GOOGLE_API_KEY (Gemini)

.venv/bin/adl-orchestrate examples/issue_opened.json         # a bug: triaged, planned, reviewed
.venv/bin/adl-orchestrate examples/rule_change.json          # pauses if the plan changes a stop-loss rule
.venv/bin/adl-orchestrate examples/merge_conflict.json        # pauses: a trading parameter
.venv/bin/adl-orchestrate examples/merge_conflict.json --answer "keep 2.0"
.venv/bin/pytest -q && .venv/bin/ruff check . && .venv/bin/mypy src

# Free developer agents (E7, #31): the top 2 Ready stories, planned by the orchestrator and
# coded by Aider on Gemini Flash → Flash-Lite, then Claude Code; needs Aider (https://aider.chat/docs/install.html)
.venv/bin/adl-develop --dry-run            # what would start
.venv/bin/adl-develop --parallel 2         # build the top 2 Ready cards, once
.venv/bin/adl-develop --watch 30           # keep 2 slots busy, checking every 30 minutes
# Premium step (on by default; ADL_PREMIUM_ENABLED=false turns it off): Claude Code tries a card
# the free models failed, at most ADL_PREMIUM_RUNS_PER_DAY (2) runs a UTC day; see docs/process.md
.venv/bin/adl-bench --issue 20 --issue 22 --dry-run   # ADR 0005 benchmark: see the ADR to run it
.venv/bin/adl-schedule once --dry-run      # run controls (#32): would the top Ready card start?
.venv/bin/adl-schedule summary             # the week's token spend, for epic #7 (printed only)

# Data platform (E1): 30-second candles from Deribit trades, public data, no key
.venv/bin/adl-candles backfill --start 2026-12-16 --end 2026-12-17   # Parquet under data/
.venv/bin/adl-candles check --hours 6      # our 5 m (from 30 s) vs Deribit's own candles
.venv/bin/adl-candles record               # live, from the trades WebSocket
.venv/bin/adl-candles retain               # daily: record the ended days' wall touches, roll old candles and walls up, raw flow kept 90 days (ADL_RAW_FLOW_DAYS), equity snapshots 2 years; under 10 GB free it warns, under 5 GB it deletes the oldest raw flow days, nothing else
.venv/bin/adl-walls record                 # 0DTE walls a minute; range = wall ± 0.10/0.20/0.30 % by UTC day type (ADL_WALL_HALF_WIDTH_PCT_*, ADL_HOLIDAYS)
.venv/bin/adl-walls ranges show            # the active half-widths, their source (file or env), today's day type and ranges
.venv/bin/adl-walls ranges set --normal 0.15   # change them at runtime (#139): the recorder's next minute, no restart
.venv/bin/adl-walls ranges reset           # back to the env widths
.venv/bin/adl-walls touches --days 7       # per wall and day: minutes inside its range, entries, furthest move past it (% and σ)
.venv/bin/adl-flow record                  # flow every second for ADL_ASSET: trades + DOM, raw too
.venv/bin/adl-flow age                     # age of the last flow row (C10 allows at most 1 s)

# Monitor (E9, #27, #28, #29): the live charts with the walls and the day σ, Times & Trades and the DOM, http://127.0.0.1:8000 (no login yet: this machine only)
# The walls and the day σ are the ones `adl-walls record` stores (same --root): never fetched from Deribit.
.venv/bin/pip install -e ".[dev,monitor]"
(cd frontend && npm ci && npm run build)   # the page, served by adl-monitor from frontend/dist
# top bar (#30): a read-only testnet key in .env, DERIBIT_READ_CLIENT_ID/SECRET + DERIBIT_ENV=testnet
# every trade live (#102): ADL_FLOW_RAW=true + a MAINNET read-only key, DERIBIT_MAINNET_READ_CLIENT_ID/SECRET (else 100 ms)
.venv/bin/adl-monitor                      # GET /api/candles?tf=30s|5m|15m|1h, GET /api/walls, WS /ws/market, WS /ws/flow, WS /ws/account
# pages (#154): / Overview, /detail the bot's journal (GET /api/journal?date=YYYY-MM-DD, --journal-root), /performance the accumulated P&L and BTC balance by period (GET /api/performance?period=8h&unit=btc, #155), /settings the wall ranges' widths per side (#166, /api/settings/ranges)
# anchored volume profile (#247, GET /api/volume-profile): on the 5 min and 30 s charts (#257; never 15 min or 1 h), a histogram at the right edge from the 5/5 swing where the move started (else 00:00 UTC), its POC line and its node band; one "Volume profile" switch for both, remembered on the device. The bot journals it with each decision and on every mark's evidence (Detail page). Drawn and recorded only: no rule reads it
# stable walls in shadow (#249): the walls recorder also writes two stable rankings beside today's walls (stable_strong_*, stable_safe_*); the 5 min chart's "Walls: today · stable (strong) · stable (safe)" selector draws one, labelled "not traded", remembered on the device (default today). The bot trades today's walls only; see docs/research/stable-walls.md
(cd frontend && npm run dev)               # or: the page on Vite with hot reload, talking to :8000
(cd frontend && npm test && npm run e2e)   # unit tests; browser tests on a phone and a desktop

# RAG corpus (E6, #22): the PRD, ADRs and decisions, answered with citations (ADR 0009)
.venv/bin/pip install -e ".[dev,rag,rag-embed]"   # + rag-eval for Ragas
.venv/bin/adl-rag index                    # local embeddings into Qdrant under data/rag/
.venv/bin/adl-rag ask "what happens at 00:00 UTC to open positions?"
.venv/bin/adl-rag serve                    # POST /ask, POST /reindex on 127.0.0.1:8000
.venv/bin/adl-rag eval [--ragas]           # golden-set hit rate (+ Ragas, judged by the light tier)
.venv/bin/pytest -m embeddings             # opt-in: hit rate on the real model (cached, offline)
.venv/bin/pytest -m ragas                  # opt-in: Ragas, needs Ollama or a key; never in CI
```

## Deploy

The recorders run 24/7 in Docker, because order-book and flow history cannot be backfilled: a day not recorded is lost ([#35](https://github.com/rchau73/agentic-daytrade-lab/issues/35)).
One stack per bot, and one asset per bot (`ADL_ASSET`, default BTC); a second asset is a second stack with its own data.

```bash
scripts/deploy.sh up                  # build the image here, then (guard quiet) start the stack, wait until healthy;
                                      # a running bot is recreated on the new image, a stopped one stays stopped
scripts/deploy.sh up --wait           # busy? retry the guard every 30 s for up to 30 min
scripts/deploy.sh up --force          # restart even when busy (prints a warning; a running bot resumes from its journal)
scripts/deploy.sh build               # build the image only: allowed while busy, nothing restarts
scripts/deploy.sh guard               # is it safe to load the machine now? exit 0 quiet, 1 busy
scripts/deploy.sh status              # containers, health, each one's image id (OLD IMAGE when not recreated), data age
scripts/deploy.sh logs walls --follow # one service's logs (all of them without a name)
scripts/deploy.sh up --tag <sha>      # run the image CI pushed for that commit; an older sha = rollback
scripts/deploy.sh rollback            # back to the image before the last deploy (:rollback-1), same guard
                                      # (each healthy `up` keeps :local, :rollback-1, :rollback-2 and removes
                                      # this project's older images only; never another project's, never forced)
scripts/deploy.sh down                # stop the stack; the data volume is kept
scripts/deploy.sh start-bot           # start the bot on Deribit testnet (#109): the owner, or the PM after a deploy
scripts/deploy.sh start-bot --owner   # the owner only: also lifts a pause the owner set from the monitor (#373)
scripts/deploy.sh stop-bot            # no new entries; resting entries cancelled, stops kept
scripts/deploy.sh stop-bot --flatten  # the kill switch (C11): cancel everything, flatten, idle
scripts/deploy.sh ranges show         # the wall ranges' half-widths now, their source, today's ranges
scripts/deploy.sh ranges set --normal 0.15   # change them, no deploy: applies within a minute
scripts/deploy.sh ranges reset        # back to ADL_WALL_HALF_WIDTH_PCT_* (else 0.10 / 0.20 / 0.30 %)
```

| Service | Process | Healthy when |
|---|---|---|
| `recorder` | `adl-candles record` (30 s candles of `<ADL_ASSET>-PERPETUAL`) | the last closed candle is under 2 min old |
| `walls` | `adl-walls record` (0DTE walls, one row a minute) | the last row is under 3 min old |
| `flow` | `adl-flow record` (flow features every second, raw trades and book) | the last row is at most 1 s old (C10); up to 30 min to start, while it reads the day's trades |
| `retention` | `adl-candles retain`, at start and then every 24 h | (no check: it sleeps) |
| `monitor` | `adl-monitor` (the live chart page, http://127.0.0.1:8000; `ADL_MONITOR_PORT` changes the port) | the server answers `/api/health` |
| `books` | `adl-books` (#106, #152): at 00:00 UTC the collateral, the DVOL margin band, the initial-margin rate (`private/get_margins`; the last recorded one if it fails), B and the day's limits under `books/<ASSET>/<day>.parquet` (missed 00:00, e.g. a restart: a late book at its first run that day, #123, its gap in `books/<ASSET>/log/<day>.jsonl`); deposits and withdrawals flagged; every minute the account's equity snapshot under `account/<ASSET>/date=<day>/` for the Performance page (#155) | (no check: a book is written once a day) |
| `bot` | `adl-bot run` (#109): the playbook on Deribit testnet. Not started by `up` (compose profile `bot`); the owner, or the product manager restoring it after a deploy, starts it with `start-bot` (docs/process.md). Once running, `up` recreates it on the new image (#133) | (no check: it journals every tick's outcome under `journal/<ASSET>/<day>.jsonl` in the `bot` volume) |
| `analyst` | `adl-analyst schedule` (#180): each night from 01:00 to 06:00 BRT the day's report on the live and shadow trades, and the week's on Saturday night, under `reports/analyst/<day>.md` and `.json` in the `reports` volume (the monitor's Research page reads it, read only). Statistics in code; the narrative from Ollama on the host, every number checked against the statistics; without a model, the statistics only. `adl-analyst run --period day\|week [--date …]` writes one now. Reads the journal and the data read only: it never changes the bot. Each report also studies the owner's cases (#203, "★ I'd take this" on the monitor's charts, kept in the `cases` volume): the features at the moment, the similar moments in the research store (mounted read only from `ADL_RESEARCH_DATA_DIR`, default `./research-data`) and the case's plan replayed on them, with a shadow hypothesis once 10 cases share a pattern | (no check: it sleeps by day) |
| `markets` | `adl-research markets` (#217), at start and then every 12 h: BTC and the traditional markets. The S&P 500, the Nasdaq-100, the broad dollar index, the VIX and the 10-year yield from FRED's public CSV, gold (COMEX futures) from Yahoo Finance's public chart (unofficial: when it fails the rest go on), one request a series; BTC's closes at the US close (16:00 New York) and 00:00 UTC from the candles. It writes only `cross_asset/` in the research store (`ADL_RESEARCH_DATA_DIR`, default `./research-data`; create `research-data/cross_asset` first, and on Linux `chown 10001` it): the 30- and 90-day correlations, BTC's beta to the Nasdaq-100 and the regime flag, which the Research page and the week's report show. The bot never reads it | (no check: it sleeps) |

- [Dockerfile](Dockerfile): Python 3.13 slim, the package installed, a non-root user; [.dockerignore](.dockerignore) lets in only the package, so no `.env`, `data/` or `.git` can reach the image.
- [compose.yaml](compose.yaml): `restart: unless-stopped`, logs capped at 30 MB a service, data in the named volume `adl-<asset>_data` (set `ADL_DATA_DIR=./data` to use a host folder instead; on Linux, `chown 10001 data` first, the image's user).
  The recorders get only the `ADL_*` settings, read from the shell or `.env` at start: they use public data, so the API keys never enter their containers.
  The monitor also gets `DERIBIT_READ_CLIENT_ID`, `DERIBIT_READ_CLIENT_SECRET` and `DERIBIT_ENV`: its own read-only testnet key (scope `account:read`) for the top bar's balance (#30), never the trading key. Without it the bar says "account not connected"; a key that can trade is refused ("read-only key needed").
  The `books` service gets the same three names, to read the balance at 00:00 UTC; without them it records nothing and the bar says why.
  Only the `bot` service gets the trading key, `DERIBIT_CLIENT_ID` and `DERIBIT_CLIENT_SECRET` (the bot's own testnet sub-account), with `DERIBIT_ENV` fixed to `testnet`: the order client refuses anything else. It mounts the data read only and writes only its `bot` volume (the journal and the stop switch), which the monitor mounts read only to draw the trades.
- The bot (#109): each 30-second close (from the stored candles, never a forming one) runs the entries and exit 5, each 5-minute close the exits and the decision; a slice is B ÷ 5 of notional in 10 USD contracts, B from the day's book (the DVOL margin band over the exchange's initial-margin rate, #152), made smaller when the trade at its stop would not fit in the drawdown left; every order passes `check_order`, and `close_all_due` flattens. Every intent is journaled before its order is sent, and labels are never reused, so a restart resumes the open trade from the journal and the exchange and sends nothing twice; an account holding anything the journal does not name is refused (exit code 3). `adl-bot status` prints the switch, the journal it read and the open trade (side, slices, filled, average entry, stops, exits taken), read by the same function as `adl-guard`; in the stack `ADL_DATA_ROOT` and `ADL_JOURNAL_ROOT` point both at the bot's own journal, so `docker exec adl-btc-bot-1 adl-bot status` needs no arguments, and a journal missing where it looked exits 1 instead of printing "none" (#135).
- The guard (#124): a redeploy restarts the recorders the bot reads, and heavy work (an image build, the coding benchmark) once pushed the load to about 20 while the price was at the call range, until the stack stopped answering. `adl-guard` reads the stores only and says **busy** when the last price is within one range width of any ranked wall range (ranks 1-3 a side, all traded since #164; inside it, or within its half-width either side: call range 45,272.5-45,727.5 is busy from 45,045 to 45,955), while the bot has an order request in flight (since #393 a trade open no longer holds a deploy: the restarted bot resumes it), or when the candles or walls are stale (it cannot tell); otherwise **quiet**. `deploy.sh up` builds (or pulls) first, then asks the guard before restarting anything, and refuses when busy ("busy: price 45,300.0 inside the call range ..."); `--wait` retries, `--force` overrides. The guard runs in the running monitor (`docker compose exec -T monitor adl-guard`), whose data and journal mounts are read only; when the running image predates the guard, in a one-off container of the image just built. A stack that is down has nothing at risk: quiet. `start-bot` and `stop-bot` never ask it.
- The wall ranges at runtime (#139): `scripts/deploy.sh ranges set --quiet 0.1 --normal 0.2 --high 0.3` (any of the three; the others keep their active value) runs `adl-walls ranges set` in the running `walls` container, which validates the widths (each above 0 and at most 2 %, quiet ≤ normal ≤ high) and writes `settings/wall_ranges.json` in the data volume atomically. The recorder rereads it at each minute's snapshot, so the change applies within a minute, with no restart and no guard; the log says `wall ranges changed: old -> new` once. A valid file overrides `ADL_WALL_HALF_WIDTH_PCT_*`; a missing one means the env widths; a bad one is ignored with a warning. `ranges show` prints the active widths, their source and today's ranges; `ranges reset` deletes the file. Each wall row stores the half-width it used; stored rows are never rewritten, and the bot's zone and stop, the guard, the monitor and the touch statistics all read the range from the row (an open trade keeps the range journaled at its decision).
- Per side, and from the page (#166): the call and the put ranges can have their own widths. The file holds `{"call": {"quiet", "normal", "high"}, "put": {...}}`; the old flat form means both sides. `ranges set|show|reset --side call|put` changes or shows one side (both when omitted; `reset --side put` puts that side back to the env widths). The monitor's **Settings** page (http://127.0.0.1:8000/settings) shows the active widths and their source, a preview of today's ranges for the latest walls as you type (computed by the server), and the last changes; Save applies from the next minute to new wall rows, ranges already recorded and open trades keep theirs. The file lives in its own `settings` volume (`ADL_SETTINGS_DIR=/app/settings`, mounted by `walls` and `monitor` only); a file from #139 under the data volume's `settings/` moves there when the walls recorder starts. Each wall row records `call_half_width_pct` and `put_half_width_pct`; `half_width_pct` is the width both used, or empty when they differ.
- The bot follows the deploy (#133): the bot runs under the compose profile `bot`, which `up` does not name, so it once stayed on the old image and crashed on a book the new one wrote. Now `up`, after the guard allows the restart, also recreates the bot when its container is running (`docker compose --profile bot up -d --no-build --no-deps bot`); a stopped bot stays stopped. Since #393 the guard no longer refuses for a trade open: the bot restarts and resumes its trade from the journal and the exchange. `deploy.sh status` prints each service's image id and `OLD IMAGE: <tag> is now <id>` for a container still running an older image than its tag (`:local`, or the `--tag` sha) names.
- The night benchmark (#124): `scripts/bench-night.sh run` runs `adl-bench` only between 01:00 and 06:00 BRT (04:00-09:00 UTC), under `nice -n 19` in its own process group, pauses the group (SIGSTOP) while `deploy.sh guard` says busy and continues it (SIGCONT) when quiet, stops it at 06:00, and unloads the Ollama model (`ollama stop`). The next night resumes from `.adl/bench/runs.jsonl` (`adl-bench --skip-done`). The issues and options: `ADL_BENCH_ISSUES` / `ADL_BENCH_OPTIONS`, else `ISSUES="..."` / `OPTIONS="..."` lines in `.adl/bench/night.conf`, else issues 53 57 56 79 99 84 50 25 72 60 with `aider-gemini` and `aider-ollama`. Schedule it once with `scripts/bench-night.sh install` (a launchd user agent from [scripts/launchd/](scripts/launchd/), started every hour, doing nothing outside the window; log in `.adl/bench/night.log`); `scripts/bench-night.sh uninstall` removes it. Do not run `adl-bench` by hand in the day.
- The health checks (`python -m agentic_daytrade_lab.data.health`) read what each recorder last wrote; `adl-candles age`, `adl-walls age` and `adl-flow age` print the same.
- CI ([image workflow](.github/workflows/image.yml)) builds the image on every pull request and, on a merge to main, pushes `ghcr.io/rchau73/agentic-daytrade-lab:<sha>` and `:main` (amd64 and arm64).
- To copy the data out of the volume: `docker run --rm -v adl-btc_data:/data -v "$PWD":/out alpine cp -r /data /out/data-copy`.
- Manual trading from the monitor (#269, PRD E9, C13; the chart UI is #270): the owner's orders go through the bot, never around it. The monitor writes each click as a command file in the `manual` volume (its third writable mount, `ADL_MANUAL_DIR`); the bot, the one process with the trading key, reads the folder every tick (0.25 s), executes it on its own order client and sub-account, and answers in its `bot` volume, with the desk's state (`manual/<ASSET>/state.json`) the page reads. A command not read within 5 s is never executed. API: `GET /api/manual/session` (the page's token), `GET /api/manual/state` (also `manual_state` on `/ws/market`), `POST /api/manual/order {side, price | market}`, `/move {order, price}`, `/cancel {order}`, `/flatten`, and `POST /api/bot/auto {on}` (the bot's automatic trading: off is `stop-bot`'s pause switch, its open trade kept); every POST needs the `X-ADL-Token` header and the monitor's own `Origin` on a loopback host, else 403. A long above the last price is a buy stop-limit, below it a buy limit (a short mirrors it), or market; one slice (B ÷ 5), at most 5. Each entry is an OCO bracket: a stop 50 points against at the fill, and a reduce-only target from the bot's exit rules (slice n on the n-th exit, re-read each 5-minute close; 50 points in favour when there is no level; pinned once the owner moves it); one leg's fill cancels the other, flat cancels what is left. Labels `adl-<run>-m<trade>-<n>`, `-stop`, `-tp`: a restart resumes them as the bot's own. Refused while the bot has a trade open; the bot opens no trade while a manual one is open or pending; C9-C11 apply; the manual book has its own limits (−0.5 % of B a day, −1.5 % a week) and is out of every bot metric. Every action is a `manual` journal line with the market as the bot reads it (5 min and 30 s OHLC, EMA 9, SMA 20, VWAP, RSI, the walls, the flow gate, the bot's decision). Since #393 the guard names a manual trade open, no longer busy: a restart resumes it.
- The bot's own trade on the 5 min and 30 s charts, read only, the same view as the manual trade: its position line at the average entry ("Bot · Long 2/5 · USD · average · live P&L"), a stop line per price ("BOT · Stop E1+E2 · … · reason"), a target per exit step ("BOT · X1 · X2 SMA 20 · …"; the runner's once X5 is taken) and each resting entry dashed at its trigger, the 30 s stop entries and re-entries included ("BOT · re-entry buy-stop · … · trigger …"). A line the bot moves (the 5-minute re-read of the targets, a 30 s re-arm, a stop to break-even) keeps a fading trail and a "moved from" tag for 5 s. The bot lists every order of its run that rests, with its role, from its order state (`bot/bot_orders.py`), in the manual state file it already writes (`bot_orders`); the monitor sends them as `bot_orders` on `/ws/market` only when they change, from the same read. The Open trade box lists them too.
- The monitor has no login yet: its port is published on the host's 127.0.0.1 only, and it mounts the data read-only. Its one writable mount is the `settings` volume (#166), where the Settings page writes the wall ranges' widths and nothing else; **the Settings page is local only until login exists**: anyone who can open the page on this machine can change the widths.
- Later service (not built yet): the orchestrator.

## Agent skills

The repository ships its own [Claude Code skills](.claude/skills/), so any agent session opened here works with the same roles and rules:

| Skill | Role |
|---|---|
| [product-manager](.claude/skills/product-manager/SKILL.md) | Owns the PRD, records the owner's decisions, writes buildable stories under their epics |
| [daytrade-specialist](.claude/skills/daytrade-specialist/SKILL.md) | The trading brain: turns the owner's method into hypotheses, research requests and verdicts, and keeps the three tiers of rules straight |
| [ux-designer](.claude/skills/ux-designer/SKILL.md) | Designs the monitor: prototypes for the owner's approval, then handoff specs |

## Documentation

- [How the agents work](docs/process.md): who does what, what waits for the owner, the board, what the agents may deploy.
- [Product requirements](docs/product/PRD.md) and [decisions](docs/product/decisions/)
- [Architecture decision records](docs/adr/README.md)
- [Diagrams](docs/diagrams/README.md): the system design and a state diagram per main workflow, as Mermaid with high-resolution PNG and SVG, checked in CI against their sources and the code

## Tech stack

Python 3.12 · LangGraph · LangChain · Ollama · Gemini · Pydantic · DuckDB · sentence-transformers · Qdrant · Ragas · FastAPI · pytest · ruff · mypy · GitHub Actions — planned: NautilusTrader · PyTorch models · MLflow · Evidently · Prefect · Langfuse · MCP

## License

MIT
