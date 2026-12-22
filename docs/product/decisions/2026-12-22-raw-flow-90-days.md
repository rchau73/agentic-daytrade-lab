# Keep the raw DOM and Times & Trades for 90 days; keep two images for rollback

Date: 2026-12-22 · Decided by: the owner · Recorded by: PM · PRD v3.27 (E1 retention)

## Context

E5 M3 (flow confirmation, a sequence model on second-by-second trades and book) needs months of recorded order book. The raw flow was kept 5 days (2026-12-17). Measured on 2026-12-22: raw DOM + T&T ≈ 70–96 MB a day, flow features ≈ 18–26 MB a day; 90 days of raw ≈ 8 GB. The disk had ≈ 25 GiB free; old images of this project held ≈ 11 GB.

## Decision

1. **Raw DOM and Times & Trades are kept 90 days** (was 5). The per-second flow features stay as they are (2 years). Older raw is deleted as stale; candles keep their roll-up schedule.
2. **A disk guard:** the retention service checks the free space; below **10 GB** it alerts on the monitor, and below **5 GB** it deletes the oldest raw flow first (never candles, walls, the journal or the books) and journals what it deleted.
3. **Images:** the deploy keeps the **current image plus two previous ones** for rollback (tagged `rollback-1`, `rollback-2`) and removes this project's older images. Other projects' images are never touched.
