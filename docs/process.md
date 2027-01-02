# How the agents work

The agents run the delivery by themselves.
The owner is needed only for policy: trading-rule decisions, secrets and legal questions.
Everything else (the UI, improvements, tests, backtests, studies, analyses, merges and deploys, starting and stopping the testnet bot around a deploy) the agents run by themselves (the owner, 2026-12-23).

## Who does what

| Agent | Does on its own |
|---|---|
| **Product manager** | Writes stories from the epics and the PRD, links each one as a sub-issue of its epic, sets Priority (P0–P2) and Size, moves stories from Backlog to Ready, keeps a story with open dependencies in Backlog. |
| **Developer** | Takes the top card in Ready, branches, builds with tests, opens the pull request. The free developer agents (`adl-develop`) do this with free models: at most 2 cards at once, each labelled `agent:free`; they take only cards labelled `story`, and a card labelled `no-free-agent` (design work) is left to the others (`orchestrator/board.py`, `next_cards`). A developer agent, free or a session's sub-agent, never merges, deploys or starts the bot. |
| **Reviewer** | Reviews the pull request. When CI is green and the review is clean, the product manager (the main Claude session) merges it. |
| **UX designer** | Designs and prototypes the monitor (E9) and publishes the prototype on the epic. |

## What waits for the owner

- **Tier 1 and tier 2 rule decisions** (the constitution, E3, and the playbook, E4): the PRD and its decision files (`docs/product/`). The owner merges those pull requests: that merge is the approval.
- **The code that implements an approved decision** (`src/agentic_daytrade_lab/trading/`) is merged by the product manager (the main Claude session) after its review, green CI and, for a rule change, a replay. A choice the PRD does not cover goes back to the owner as a question, not into the code (the owner, 2026-12-23).
- **Secrets only the owner can create**, such as GitHub repository secrets or API keys.
- **Legal questions.**
- **Mainnet:** anything that would trade real money (see [Deploying](#deploying)).

## The board

[Project board](https://github.com/users/rchau73/projects/2): Backlog → Ready → In progress → In review → Done, plus **Blocked**.

- A card moves on every state change: In progress at the first commit, In review when its pull request opens, Done at the merge.
- **Blocked means the owner is needed** (a trading-rule decision, a secret or a legal question).
  The agent writes the question on the issue: what to decide, the options and its recommendation.
  The owner answers on the issue and moves the card back to Ready, and the agents pick it up again.
- A story waiting for another story stays in Backlog with "Depends on #N" in its body. It is not Blocked, because no person is needed.

**Labels** (`gh label list`): `epic` and `story`; `E1`–`E9` (the epic); `parked` (an epic not started: no stories); `agent:free` (a card a free agent holds) and `no-free-agent` (left to the others); `needs-human` (waits for the owner; `adl-poll` resumes the paused run when the owner replies and removes it); `rules-decided` (the story implements the owner's merged decision and its body cites the decision file, `docs/product/decisions/YYYY-MM-DD-<slug>.md`: the gate no longer stops on the triage model's "needs a person", and the plan review passes a step that uses exactly the story's numbers, `orchestrator/nodes.py` and `review.py`; the label without a cited file counts for nothing).

**The PM's rule for `rules-decided`:** every story filed from a merged decision gets the label and cites the decision file in its body, before it moves to Ready. Only the PM sets it, and only after the owner has merged the decision. What still stops a labelled story: a plan value not written in the story, a reviewer model asking for a person, a merge conflict on a trading parameter, and any change under `trading/` or `docs/product/` (Blocked for the owner). The owner still reviews the pull request.

## The free developer agents (`adl-develop`)

1. A card moves to In progress with `agent:free`; the orchestrator triages, gates, plans and reviews it on the free tiers.
2. An escalation is posted on the issue and the card goes to **Blocked**. A triage escalation on a story without `rules-decided` says how the PM clears a false alarm (#460, 2027-01-01).
3. Aider writes the change in its own worktree and environment, trying Gemini Flash, then Flash-Lite (Google's free tier; ADR 0011: Ollama does light work only). Aider starts with the files the story and the plan name (`coding.story_files`; those under `trading/` and `docs/product/` read-only), never the ones the checklist or "What must not change" names, and adds no file because a message mentions it (`coding.launcher`): a file the model asks for comes in the next round. Each model gets up to `ADL_MAX_ATTEMPTS` (3) rounds: after a round whose change fails ruff, mypy or pytest, the next round gets the test output as feedback on the same tree; out of rounds, the tree is reset and the next model starts.
4. **Premium step**, the third step (on unless `ADL_PREMIUM_ENABLED=false`). No free model passing → Claude Code headless (`claude -p`) gets one run of up to `ADL_PREMIUM_ROUNDS` (2) rounds, the second with the failed checks' output and the change still in the tree: a smaller model (`ADL_PREMIUM_MODEL`, `sonnet`), at most `ADL_PREMIUM_MAX_TURNS` (30) turns a round, files only inside the worktree, shell only the repo's checks and `git status`/`git diff`, no web. At most `ADL_PREMIUM_RUNS_PER_DAY` (2) runs a UTC day, counted in `.adl/checkpoints.sqlite` (`adl_premium_runs`); at the cap the card goes to **Blocked** with the reason and Claude is not called. Premium off, at the cap or failing too → **Blocked** with the reason.
   Each card's Aider transcripts and Claude Code's reports are kept in `.adl/develop/logs/` (`<issue>-<coder>.md`, `<issue>-claude-code.jsonl`), outside the worktree, which is reset after a failure.
5. The pull request records the tier in its body (`**Tier:** free — aider gemini/…` or `**Tier:** premium — claude-code sonnet`), with the rounds and the tokens the tool reported.
6. A change to `src/agentic_daytrade_lab/trading/` or `docs/product/` (tier 1/2 rules, the PRD) → the pull request opens and the card goes to **Blocked** for the owner.
7. Otherwise the pull request opens (`agent:free`, whatever the tier) and the card moves to **In review**. A reviewer reads every free-model change before it is merged.

API keys reach Aider through the process environment, never the command line or a log.
Claude Code uses the owner's own sign-in on the machine; no key is passed.

## Run controls (#32)

The agents run unattended within these limits, all settings (`.env.example`):

| Control | Setting | What happens |
|---|---|---|
| WIP limit | `ADL_WIP_LIMIT` (2) | At most this many `agent:free` cards In progress. The board column is the lock: a card In progress is never picked twice. |
| Run budget | `ADL_RUN_TOKEN_BUDGET` (50,000) | Tokens of one run (one LangGraph thread), from each reply's usage metadata. At the budget the run stops **before** its next model call, the card goes to **Blocked** with the spend, and no further call is made. |
| Day budget | `ADL_DAY_TOKEN_BUDGET` (1,000,000) | All runs in one UTC day. Spent: runs stop the same way and the scheduler starts nothing until 00:00 UTC. |
| Load guard | `ADL_SCHEDULE_MAX_LOAD` (8) | No card starts while the 5-minute load is over this, or while `scripts/deploy.sh guard` says busy (an order in flight, the price at a wall unless the bot is paused and flat) or cannot answer: it fails closed. A run that starts is niced (`os.nice(19)`), with every child. The owner, 2026-12-28. |
| Provider quota | `ADL_PROVIDER_DAY_TOKENS` (none by default; e.g. `{"gemini": 200000}`) | A provider at its own daily quota is skipped in its tier and the next one answers; Ollama, local, has none (ADR 0004). |
| Daily quota | (the provider's) | A model whose provider answers that its **daily** quota is spent (Google: requests per day per model) is skipped by every run and tier until the quota resets: the provider's named wait, else midnight Pacific. Recorded in `.adl/checkpoints.sqlite` (`adl_quota_skips`); a per-minute limit skips nothing. A round at the daily quota ends that model's rounds. |
| Premium runs | `ADL_PREMIUM_ENABLED` (true), `ADL_PREMIUM_RUNS_PER_DAY` (2) | Claude Code runs a UTC day, after the free models fail (#31). On by default since 2027-01-01. At the cap the card goes to **Blocked** with the reason and no Claude call is made. |
| Traces | `ADL_LANGFUSE_PUBLIC_KEY`, `ADL_LANGFUSE_SECRET_KEY`, `ADL_LANGFUSE_BASE_URL` | Optional Langfuse traces of every node and model call (extra `langfuse`). Unset: nothing is sent. |

The spend lives in the checkpoint database (`.adl/checkpoints.sqlite`, tables `adl_token_usage` and `adl_budget_stops`).
Aider's and Claude Code's own calls (the coding step) are not metered: only the orchestrator's. The premium step is capped by runs, not tokens.

**Scheduler.** GitHub events (`adl-poll`) are the main trigger; `adl-schedule once` is the safety net: it starts the top Ready card when a slot is free, today's budget is not spent and the machine is quiet (the load guard above).
Run it every 30 minutes from the clone with cron (the owner installs it; nothing in the repository does):

```cron
*/30 * * * * cd ~/dev/python/agentic-daytrade-lab && .venv/bin/adl-schedule once >> .adl/schedule.log 2>&1
```

It is not a compose service: it needs `gh` signed in and Aider, which the recorders' image does not carry.

**Weekly summary.** `adl-schedule summary` prints the week's tokens per day and provider, and the runs stopped by a budget, as the comment for epic #7; it never posts. To post it: `adl-schedule summary > /tmp/s.md && gh issue comment 7 --body-file /tmp/s.md` (drop the last hint line first).

## How the board maps to the orchestrator

The board's columns are where a card waits.
The [orchestrator graph](diagrams/README.md) is one run of the agents, which takes seconds.
Each result of a run moves the card:

| Orchestrator result | Card moves to |
|---|---|
| `Planned` (triage → gate → planning → reviewing) | Ready |
| `Escalated` (`interrupt()`, waiting for the owner) | Blocked |
| CI failed or merge conflict (entry at `Gate`) | stays In review until the fix |
| Pull request merged | Done |

`adl-poll` (#14) connects the orchestrator to GitHub events, so these moves happen without a person.

## Deploying

The long-running processes run in Docker, one stack per bot, started with `scripts/deploy.sh` (README, "Deploy").
CI builds the image on every pull request and pushes `ghcr.io/rchau73/agentic-daytrade-lab:<sha>` on every merge to main.

| What | Who may deploy it |
|---|---|
| The recorders (`recorder`, `walls`, `flow`, `xmarkets`, `retention`, `markets`) and the nightly `books` and `analyst`: public market data, no trading key | The product manager: `scripts/deploy.sh up`, `up --tag <sha>` or `rollback`. Coding agents and sub-agents never deploy |
| The monitor (E9): reads the stores; writes only the owner's settings, cases and manual command files | The product manager, with `up` |
| The bot on **testnet** (it places orders) | The product manager (the main Claude session): deploys it, pauses it (`stop-bot`) before a deploy and starts it again (`start-bot`) afterwards, restoring the state it had. A bot the owner paused stays paused (#373, the owner 2026-12-28): the control file records who paused it, and when the pause is the owner's (the monitor's Auto switch) `stop-bot` leaves it the owner's and `start-bot` refuses (exit 1, "Auto stays paused: the owner paused it at HH:MM BRT … from the monitor"), starting nothing. Only the owner lifts it: the monitor's Auto switch, or `start-bot --owner`, the owner's own override, which the PM never uses. A pause `stop-bot` set is cleared by `start-bot` as before; the kill switch (`stop-bot --flatten`) is unchanged: only `start-bot` clears it. Developer agents never deploy or start it (the owner, 2026-12-23) |
| Anything that would trade on **mainnet** | **The owner only.** No mainnet trading key is configured |
| Exchange API keys and other secrets | The owner, in `.env` on the host; never in the image, `compose.yaml`, a log or the repository |

No deploy while it matters (#124): `scripts/deploy.sh up` asks `adl-guard` before it restarts anything and refuses while the price is within one range width of any ranked wall range (ranks 1-3, #164), the bot has an order request in flight (sent, not yet answered) or the data is stale. With the bot paused or stopped, no trade open (the bot's or a manual one) and no order in flight, a wall does not hold it (the owner, 2026-12-27 and 2026-12-30: no trade can be raised): the guard names it as ignored. A trade open no longer holds a deploy (#393, decision 2026-12-28 "the exchange is the truth"): the restarted bot resumes it from the journal and the exchange, and its start line journals what it found and how long it was down (`reconciled`, `down_s`). After a deploy with a trade open, check that start line and the trade's stops on the monitor (runbook: `docs/engineering/performance-and-reliability.md` §6). The deployer waits (`up --wait`) or reports. The product manager may use `--force` only with the account flat (read with the read-only key) and the bot paused, or to restore a bot that is down; the owner may always. Building the image (`deploy.sh build`) is allowed at any time. Load-heavy work on the owner's machine (the coding benchmark, Ollama) runs only at night through `scripts/bench-night.sh`.
The deployer checks `scripts/deploy.sh status` afterwards: every recorder healthy, or the reason written on the issue.
Rollback is `scripts/deploy.sh rollback` (the image before the last deploy, kept as `:rollback-1`; `:rollback-2` is the one before) or `scripts/deploy.sh up --tag <an older sha>`; the data volume is never removed by the script, and it removes only this project's older images (#240), never another project's.
