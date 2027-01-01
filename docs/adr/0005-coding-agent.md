# 0005. Which agent writes the code

- Status: Accepted (2027-01-01, #31); the Groq and Ollama parts superseded by [0011](0011-free-tier-providers-only.md)
- Date: 2026-12-16

> **Accepted, 2027-01-01:** the benchmark closed after round 2 (see "Round 2 results" below): Aider on Gemini Flash, then Flash-Lite, then Claude Code as the capped premium step ([decision 2027-01-01](../product/decisions/2027-01-01-google-then-claude.md)).
> Some rows stayed short of 10 issues because of the free tiers' rate limits; the owner chose to start the AI SDLC rather than wait for them.

> **2026-12-31:** Groq was removed ([ADR 0011](0011-free-tier-providers-only.md)): free tiers only.
> Aider now codes on Gemini, then Gemini Lite, then local Ollama, and the benchmark's free options are `aider-gemini` and `aider-ollama`.
>
> **2027-01-01:** Ollama left the coding chain ([ADR 0011](0011-free-tier-providers-only.md)): Aider codes on Gemini Flash, then Flash-Lite, then Claude Code (the premium step, now on by default). The benchmark's free options are `aider-gemini` and `aider-gemini-lite`; `aider-ollama` runs only when named.
> `aider-groq` can no longer run; round 1's rows (1/10 passed) stay in `results.md` as "aider-groq (removed 2026-12-31)".
> The text below keeps its history.

## Context

The orchestrator (ADR 0003) plans; the next step is an agent that edits files, runs the tests and opens a pull request.
The sibling Go project uses Claude Code for this, which costs subscription usage on every ticket.
The question: can a free or local model do this work, and save that usage?

## Options

| Option | Models | Notes |
|--------|--------|-------|
| Our own LangGraph "dev" node with file and git tools | Any (ADR 0004) | Most control and the best portfolio evidence; the most work |
| [Aider](https://aider.chat) | Any, including Ollama, Groq and Gemini (via LiteLLM) | Open source, git-native (a commit per change), scriptable from Python or the CLI |
| [OpenHands](https://github.com/All-Hands-AI/OpenHands) | Any | Open source, runs the agent in a Docker sandbox; heavier |
| Goose, opencode, Cline, Continue | Any | Open-source agents (CLI or IDE) |
| Claude Code / Claude Agent SDK | Claude | Strongest results today; uses the paid subscription |

## Proposed decision

A hybrid, routed by difficulty:
- the orchestrator's light work (triage, summaries, CI log reading, review checklists) runs on Ollama and never touches the subscription;
- code changes go to Aider driven by the heavy tier (Groq → Gemini → Ollama);
- after `max_attempts` failures the orchestrator escalates — first to a person, and optionally to Claude Code as a "premium" tier, opt-in per run.

## Consequences

- Most tokens of the SDLC (triage, reading, summarising, reviewing) move off the subscription.
- Local 7–14B models on 16 GB will not match a frontier model on multi-file changes; the retry-then-escalate graph is what makes them usable, and the traces will show the success rate per tier.
- To decide: run the same ten real issues through each option and record pass rate, attempts and cost before accepting this ADR.

## How to run the benchmark

`adl-bench` (#31) replays closed issues through each option with the same coding step `adl-develop` uses (`orchestrator/coding.py`).
For each issue it finds the pull request that closed it and starts every option, in its own worktree, from the commit `main` was at just before that merge.
The coder gets the issue's title and body (no orchestrator plan: the benchmark measures the coder alone), with `ADL_MAX_ATTEMPTS` rounds for Aider and one run of at most `ADL_PREMIUM_MAX_TURNS` turns for Claude Code.

It records per run: **passed** (a non-empty change, and ruff, mypy and pytest pass), **reference tests** (the merged PR's own test files put over the change and checked again: stricter, since an agent may name things differently and still be right), attempts (rounds), tokens as each tool reports them, and wall time.

The owner runs it from the clone, with Aider installed, the free keys in `.env`, Ollama running, and `claude` signed in:

```sh
# 1. Pick ten closed stories, small to medium, each closed by one merged PR with tests.
# 2. Check what it found (nothing is run):
.venv/bin/adl-bench --issue 20 --issue 22 ... --dry-run
# 3. The free options (Aider on Gemini and Ollama):
.venv/bin/adl-bench --issue 20 --issue 22 ...
# 4. Claude Code, only when named (it uses the subscription; not counted in ADL_PREMIUM_RUNS_PER_DAY):
.venv/bin/adl-bench --issue 20 --issue 22 ... --option claude-code
```

Options: `aider-gemini`, `aider-gemini-lite`, `aider-ollama`, `claude-code` (repeat `--option`; default: the two Gemini ones; `aider-ollama` and `claude-code` only when named).
`aider-groq` (round 1) was removed on 2026-12-31 (ADR 0011): `--option aider-groq` is refused, and its rows show in `results.md` as "aider-groq (removed 2026-12-31)".
Results go to `.adl/bench/` (`--out`): `runs.jsonl`, one line per run as it ends, and `results.md`, the table per option (pass rate, reference tests, mean attempts, tokens, mean time) and every run, rebuilt from all the runs in the folder after each invocation, so options run on different days add up (start a new folder for a fresh benchmark).
Ten issues × two free options take hours (each run installs the worktree's environment and runs the full checks), and the free daily quotas (Gemini about 20 requests a day) may need two days: run one option per day with `--option`.

**Rate limits (2026-12-31, #425).** Gemini 3.8 Flash's free tier is 5 requests a minute and 20 a day (Flash-Lite: 15 and 500), read in AI Studio by the owner; one Aider run spends several requests.
Round 2's first night spent the day's quota in two issues: the next seven Gemini runs reported 0 tokens and "no file changed".
- **A refusal for quota is recorded as `rate limited`**, never as the model's failure: Aider's output names it (`RateLimitError`, `RESOURCE_EXHAUSTED`, 429).
- **That option then stops for the night**, and the pair is run again the next night. The summary does not count rate-limited rows.
- **No browser tabs:** on such an error Aider offers to open the provider's quota page, and `--yes-always` accepts it. Aider now runs with `BROWSER=true`, so nothing opens.

**Why Ollama changed no file (2026-12-31, #425).** Its replies held code, but Aider applied none of it and said nothing.
- **The cause:** Aider's "whole" format fences each file listing with the first fence that no file in the chat contains. AGENTS.md (read-only) and `tests/conftest.py` contain ``` lines, so Aider asks for four backticks. qwen2.5-coder 7B answers with three, and Aider finds no listing.
- **The fix:** when a round changes no file but the reply holds fenced code, the next round repeats the brief with a hint naming the fence (`FORMAT_HINT`). On #53 the second round's edits were applied.
- **The hint was not enough** (#56: three rounds of ``` replies, each asked for ````). So in the benchmark Aider runs Ollama through a launcher, `THREE_BACKTICKS`, that keeps the ``` fence whatever the chat files hold.
  - Aider's code is unchanged; only its fence choice is.
  - The cost: a file whose own lines start with ``` cannot be rewritten whole, and the checks then fail on it, visibly.
  - On #56 the edits were applied; the checks then failed on the model's own ruff errors, a real result.
  - Gemini keeps Aider's fences.
- **Also:**
  - Aider answers in English (`--chat-language`; it followed the machine's pt-BR locale);
  - its output is plain (`--no-pretty`);
  - each run's transcript is kept in `.adl/bench/logs/`.

**More options (2026-12-31):**
- `aider-gemini-lite` (Flash-Lite: 15 requests a minute, 500 a day on the free tier);
- `--guides none`: the brief without the checklist, as round 1 had it;
- `--guides` can be repeated, and `bench-night.sh` reads `GUIDES="agents none"` from `night.conf`.

## Round 2 results (closed 2027-01-01, #425)

The same 10 closed issues, replayed from their base commits, with the guidelines (`agents`: AGENTS.md and the checklist) and without (`none`: the brief alone, as in round 1).
"Reference" counts the runs whose change also passes the tests of the pull request that closed the issue.

| Option | Guides | Runs | Passed | Reference | Tokens | Mean time |
|---|---|---:|---:|---:|---:|---:|
| claude-code (Sonnet) | agents | 10 | 6 (60%) | 3 of 6 | 2.75 M | 4 min |
| aider-gemini-lite | agents | 10 | 6 (60%) | 3 of 6 | 0.97 M | 2 min |
| aider-gemini-lite | none | 10 | 7 (70%) | 3 of 7 | 0.75 M | 9 min (one 74-min hang) |
| aider-gemini (Flash) | agents | 5 | 4 (80%) | 3 of 4 | 0.10 M | 7 min |
| aider-gemini (Flash) | none | 1 | 1 | 1 of 1 | 0.01 M | 4 min |
| aider-ollama (qwen2.5-coder 7B) | agents | 5 | 0 | – | 0.84 M | 41 min |
| aider-groq (round 1, removed) | none | 10 | 1 (10%) | 0 of 1 | 0.13 M | 3 min |

**What it shows:**
- **Flash-Lite matches Claude Code's pass rate on these issues**, at a third of the tokens and no cost. Half of each one's passes also pass the merged pull request's tests: the checks are necessary, not sufficient.
- **The guidelines made no measurable difference for Flash-Lite** (6 vs 7 of 10, the same 3 reference passes); with one run per cell, one issue is noise. Two of its four failures with the guidelines were lint and format errors the checklist names: the model reads the rules and does not always apply them.
- **Flash is closed on partial data:** its free tier (5 requests a minute, 20 a day) finished 6 of its 20 runs in two days. What ran passed 5 of 6.
- **Ollama does not fit coding on this machine:** no pass in 5 runs, about 5 GB of memory and most of the CPU for 15–100 minutes a run. It does light work only (ADR 0011, amended 2027-01-01).

**Failures that were the harness, fixed:**
- Ollama's replies in the wrong fence (above).
- **No time limit on the checks:** an edit that made a test loop forever held the bench for an hour (#449: 15 minutes, then a failure).
- **"Please add these files to the chat":** the model asked for files instead of writing them (#57 without the guidelines, #99 with them, and the first real AI SDLC run, #382), and nothing changed.
  - Each round is a new Aider process, so a file added in one round is gone in the next, and a file that does not exist yet cannot be added at all.
  - Now a round that changes nothing because the reply asked for files is followed by one that starts with those files in the chat (the owner's files, such as `trading/`, read-only) and tells the model to create the new ones by writing them (`with_files_hint`).
  - Every brief also says so.

The round is closed: the project's coding chain is Gemini Flash → Flash-Lite → Claude Code (PRD v3.51). The benchmark stays available, to measure a harness change on the same 10 issues.
