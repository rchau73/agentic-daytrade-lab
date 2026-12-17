# How the agents work

The agents run the delivery by themselves.
The owner is needed only for policy: rule changes, secrets and legal questions.

## Who does what

| Agent | Does on its own |
|---|---|
| **Product manager** | Writes stories from the epics and the PRD, links each one as a sub-issue of its epic, sets Priority (P0–P2) and Size, moves stories from Backlog to Ready, keeps a story with open dependencies in Backlog. |
| **Developer** | Takes the top card in Ready, branches, builds with tests, opens the pull request. |
| **Reviewer** | Reviews the pull request. When CI is green and the review is clean, the agents merge it. |
| **UX designer** | Designs and prototypes the monitor (E9) and publishes the prototype on the epic. |

## What waits for the owner

- **Tier 1 and tier 2 rules** (the constitution, E3, and the playbook, E4) and the PRD decisions behind them: the owner merges those pull requests. The policy gate (ADR 0006) sends them to the owner.
- **Secrets only the owner can create**, such as GitHub repository secrets or API keys.
- **Legal questions.**

## The board

[Project board](https://github.com/users/rchau73/projects/2): Backlog → Ready → In progress → In review → Done, plus **Blocked**.

- A card moves on every state change: In progress at the first commit, In review when its pull request opens, Done at the merge.
- **Blocked means the owner is needed.**
  The agent writes the question on the issue: what to decide, the options and its recommendation.
  The owner answers on the issue and moves the card back to Ready, and the agents pick it up again.
- A story waiting for another story stays in Backlog with "Depends on #N" in its body. It is not Blocked, because no person is needed.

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

Story #14 connects the orchestrator to GitHub events, so these moves happen without a person.
