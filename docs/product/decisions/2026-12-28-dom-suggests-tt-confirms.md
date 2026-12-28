# How to read the flow: the DOM suggests, the T&T confirms, then decide

Date: 2026-12-28 · Decided by: the owner · Recorded by: PM · PRD v3.44 (E4 §3, E5 M3; tier 2, **the method recorded: no rule changes**)

## The owner's words

"One important thing to document on the help page, but also on how AI should combine DOM and TT: DOM indicated the trend and suggest the flow. The TT validates the suggestion as the aggression should confirm the reading, then a decision must be made."

The owner, before merging, on the two T&T panels: "There are two TT. One to read bigger aggressions (supposed to be from institutional/smart money players), so that is more important for strong movements. They should quickly be impacted reading red for selling trend and green for buying trend. The other TT helps to confirm the current trend during a trade. The combination of both usually signs a breakout moment and its direction, with DOM running like crazy." And: "Or a reversion trend. In that case it also signals to get out of a trade if it is too strong and against your trade."

## Decision

1. **The reading order is the owner's method:**
   1. the DOM suggests the direction: the heavier side, liquidity created or pulled, absorption;
   2. the T&T confirms it: the aggression pushes the same way and grows;
   3. then a decision: enter, wait or stand aside, under the playbook.

   A DOM suggestion the T&T does not confirm is no trade.
2. **The two T&T panels have different jobs:**
   - **the big players** (institutional, smart money) lead strong moves and should turn fast: red for a selling trend, green for a buying one;
   - **the flow tape** confirms the current trend during a trade;
   - **both agreeing, with the DOM moving fast** (levels pulled or eaten), usually sign a breakout and its direction, **or a reversal**. A strong reversal against an open trade is a signal to get out. It feeds the shadow "exit on reversal" (`decisions/2026-12-23-exits-beyond-the-range.md`) and the rule "Flow against" (E4 §4) without changing either.

   This is a hypothesis to measure, like the reading order: the labels' snapshot stores the big players' net, the tape's aggression and the DOM's activity at the same second.
3. **The live gate is unchanged.** It reads the T&T aggression, at least 1.2× the other side's (`decisions/2026-12-27-gate-margin-and-slip.md`).
4. **The DOM side is measured before it gates anything.** These calibrate how often a confirmed DOM suggestion beats the T&T alone:
   - the flow-state shadow;
   - the owner's flow labels from the Cockpit (#371), whose snapshot stores the DOM imbalance next to the aggression;
   - M3.

   Adding the DOM's suggestion to the live gate is a later tier-2 decision with that evidence.
5. **The Help guide teaches it** (#372, chapter 04 and the Training lessons). It links here as the authority.

## Why

The owner reads the book first for intent and the tape for proof. The models (M3) and the coding agents need that order written down, so they combine the two the same way and don't treat them as interchangeable signals.
