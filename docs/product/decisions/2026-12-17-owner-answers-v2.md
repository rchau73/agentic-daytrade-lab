# 2026-12-17 · The owner's answers to PRD v2

Decided by: the product owner, in session (2026-12-17).

| Topic | Decision | Epic |
|---|---|---|
| Wall ranges | A wall is a range, like optionsBot's flip range but narrower (example: put wall 40,000 → 39,500–40,500), sized by the day's expected volatility, rebuilt per session (US/LATAM wider, Asia/Europe narrower) | E4, E5 |
| Budget | Day budget B = the margin limit (20 %, up to 50 % with high DVOL). A trade = 5 equal entries of B ÷ 5. Daily target +2 B, daily limit −1 B; weekly goal +3 B, weekly limit −3 B. No limit on the number of trades. The bot monitors and proposes calibrations. | E3 |
| Entries | Only on candle closes. The 5-minute close decides; on 30 seconds, after a close lower, a buy-stop at the high of the next candle; repeat to improve the average price, up to 5 tranches; each needs flow confirmation | E4 |
| Stops | Initial at the range's lowest candle; after exit 1, 2 stops to break-even; after exit 2, all; re-entry only below the last average price with flow; flow strongly against after a stop → close the rest | E4 |
| Exit sizes | Starting values; monitor and optimise | E4, E5 |
| Exit levels | Confirmed as targets in the trade's favour; close levels (EMA 9, SMA 20, VWAP) merge into one; "close" is for the AI to calibrate; decisions only on 5-minute closes, 30 seconds only after a decision | E4, E5 |
| AI scope | Every "monitor" / "figure it out" becomes a data pipeline, ML or RAG study; tier 3 parameters are free for the AI to improve within the basic rules | E5, E6 |
| Orchestrator | Moves into this repository: the goal is an agentic AI SDLC portfolio | E7 |
