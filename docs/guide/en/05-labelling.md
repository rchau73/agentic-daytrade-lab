---
id: labelling
title: Labelling
covers:
  - frontend/src/components/CaseForm.tsx
  - frontend/src/lib/cases.ts
  - frontend/src/components/FlowLabels.tsx
  - frontend/src/lib/flowLabels.ts
  - src/agentic_daytrade_lab/monitor/case_store.py
  - src/agentic_daytrade_lab/analyst/case_study.py
  - src/agentic_daytrade_lab/analyst/trades.py
  - src/agentic_daytrade_lab/research/flow_labels.py
checked: 2026-12-28
---

# 05 · Labelling {#labelling}

Two ways to teach the bot: ★ cases ("I'd take this") and ⚑ flow labels.

## ★ Cases: "I'd take this" {#cases}

- Click a candle on an Overview chart, or click none to use the last closed candle. Then press "★ I'd take this".
- Choose long or short. Entry, stop and target are prefilled: the candle's close, a tick beyond its extreme, and the next wall. Change them if you want.
- Add a note on why, up to 500 characters.
- Cases are saved on this machine (`cases.json`). The bot never reads them. Edit or delete them on the Research page.
- Each night the analyst studies each case: the features at that moment, the 30 most similar past moments, and your plan replayed with fees.
- When 10 or more cases share a pattern, it is proposed as a shadow hypothesis, for you to approve.

## ⚑ Flow labels {#flow-labels}

- Open a bot trade's playback: Performance, then click a trade.
- At a moment, press L, or "⚑ Label this moment". The playback pauses. Choose one label:
  - Flow for the trade
  - Flow turning against: should exit
  - Absorption against
  - Spike only: hold
  - Flow turning in favour: should add
  - Other
- Add a note, up to 200 characters.
- Labels are the reference the bot's flow state will be judged against. Today only the research tools read them (`adl-research flow-labels`). The bot never reads them.

## A good label {#good-label}

- Label what you could see at that second, not what happened next.
- Label each change, not every second.
- Label the boring and the losing moments too: "Spike only" and "against" matter as much as "for".
- Never label on stale data.
- Use "Other" with a short note when none fits.

## How many {#how-many}

A proposal, to be confirmed: each week, in each session, review at least 3 trades with about 5 labels each, and tag at least 5 cases.
The analyst's sessions today: Asia 21:00–05:00 BRT, Europe 05:00–10:00 BRT, US 10:00–21:00 BRT.
The sessions behave differently, so the models need each one.

The stamp bar's coverage button ("⚑ 30 days", in the bar's header) counts your labels per session over the last 30 days: Asia 21–05, Europe 05–10, US 10–18 and late US 18–21 BRT, with a target of about 30 each.

## Where they go {#where-they-go}

Cases go to the nightly analyst (the Research page). Flow labels go to the flow-state studies (E5).
Today no model trains on either automatically.

A practice mode is planned for later (not built yet): it will replay a recorded day and ask what the flow is. Its answers will be saved as "practice", kept apart from your real labels.

## Quick labels {#quick-labels}

You can label flow in a bot trade's playback, or live with the quick-label stamp bar on the Overview. On the Overview, press L to arm the bar, then 1–7 to stamp the moment: seven kinds, including "Shake-out / trap". U undoes a stamp within 10 seconds, and N adds a reason. At calm moments, at most once every 15 minutes, a random "What is this?" ask can appear; one key dismisses it, and a checkbox in the bar turns it off.
