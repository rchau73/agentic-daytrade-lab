# The monitor's page (frontend)

React 19, Vite, TypeScript and lightweight-charts; built to static files that `adl-monitor`
serves from `frontend/dist` (ADR 0008). The design is [docs/design/monitor-v1-handoff.md](../docs/design/monitor-v1-handoff.md);
the Overview's layout since #347 is the "Cockpit" below.

```sh
npm ci
npm run dev          # Vite with hot reload, talking to adl-monitor on :8000
npm run build        # tsc -b, then the static files in dist/
npm run typecheck && npm run lint && npm test    # vitest (add --maxWorkers=2 on the owner's machine)
CI=1 npx playwright test --workers=2             # the browser tests (e2e/), against `vite preview` of dist/: build first
```

The browser tests serve `dist/` on 127.0.0.1:4173 (`playwright.config.ts`). Without `CI=1` they reuse a server
already on that port, which may be another worktree's build. If the port is taken, run with a temporary copy of
the config on another port (`--config`) and delete it after; never stop a process you did not start.
In a git worktree, symlink the main checkout's `node_modules` rather than installing again; `.gitignore` keeps
the link out of commits.

`src/schema.ts` is generated from `src/agentic_daytrade_lab/monitor/schema.py`
(`python -m agentic_daytrade_lab.monitor.schema_ts`): never edit it by hand.

## The Overview: Cockpit (#347)

Approved by the owner on 2026-12-28 (design option A). The charts start about 104 px from the top
and the DOM and the tapes are above the fold. Screenshot (mock data, the e2e fixtures):
[docs/design/cockpit-overview.png](../docs/design/cockpit-overview.png).

**The status strip** (`components/StatusStrip.tsx`, words in `lib/strip.ts`): one row, about 56 px,
of chips. Each chip is a real button (44 px tall, `aria-expanded`) that opens a popover
(`components/Popover.tsx`: Escape closes it and gives the focus back, a click outside closes it,
one open at a time).

| Chip | Shows | Its popover |
|---|---|---|
| Stream | `BTC-PERPETUAL · Live` | – |
| Auto · mode | "Auto on · Counted" | the Auto switch and the trading-mode switch, each saying what it does |
| Day P&L | the BTC figure, a bar from the day's drawdown to its target, "21 % of target" or "⚠ 75 % of drawdown" | the day and the week against their target and drawdown, a link to Performance |
| Balance | "22,700 USD · ½ size" | B and its band, a late book, the account's flags |
| Gamma | "▼ Negative · flip 98,700" | the regime, the flip, the spot's distance, the 0DTE expiry |
| Bot trade | "Short 2/5 · avg 46,455.5 · +12.0 bp" or "Flat" | the open trade, its exits named "Exit n · <level> <price>" |
| Data · C10 | "All fresh · oldest 0.4 s", or the stale feed named in amber or red: "Walls 3 min" | one feed per row against its C10 limit, the server's clock, the flow's channels, the disk |
| Layers ▾ | the preset, or "9 of 13" | the presets (Trading, Walls only, Review), every layer, the day's defended levels |

The Gamma chip reads the regime and the flip of the walls the charts draw (the `walls` message)
and the account stream's `regime` only when the charts have no walls: before #347 it said
"Unknown · No walls yet" beside drawn walls whenever the account stream had not sent its regime.

**The grid** (`components/PanelGrid.tsx`, `lib/layout.ts`): the panel grid of #156, with the
Cockpit as its default layout (version 2 of the saved layout). Every panel moves by the handle in
its header and resizes by its corner, with the mouse or the arrow keys; the layout is saved per
width on this device, and **Reset layout** puts the Cockpit back (and every chart's zoom). A layout
saved before #347 (another panel set) opens the Cockpit. The default, from 1280 px:

- col 1: the 5 min chart with 15 min and 1 h as tabs (the macro panes, #350, go under it);
- col 2: the 30 s chart with **Manual ▾** in its header (the manual toolbar; greyed out with its
  reason while the bot has a trade), then the Flow card (`components/FlowCard.tsx`: the flow
  state, which side leads the aggression and by how much, the entries' gate, the big players' net,
  the day's range in one line, the aggression meter);
- col 3: the DOM; col 4: the two Times & Trades panels.

The design's ~176 px DOM and ~212 px tapes are default sizes on 24 columns, the nearest whole
columns: 3 + 3 from 1600 px (about 189 px each at 1600, 229 at 1920), 3 + 4 at 1280–1599 px (about
160 + 216 px at 1366). The ladder keeps to its panel's width (a fixed table; the lane's cells truncate, the words in
their title); at 2 columns the Shadow lane shows glyphs only. Under 1280 px the default wraps (the charts
side by side, the DOM and the tapes below); under 768 px the phone's stacked page.
While the stream is lost the grid is at 45 % opacity and the Data chip names the feed.

**The entries' gate** in the Flow card ("Gate 1.2× met · buy" / "Gate 1.2× not met") reads the
bot's own settings from `GET /api/entry-gate` (`trading/entries.py`'s `DEFAULT_SETTINGS`, read
only) and its own meter: every print, the gate's half-life (15 s), not the page's filter.

**Moved to the Performance page** (`components/TodayBooks.tsx`): the day's realized and open split,
the BTC to the target and to the drawdowns, the BTC balance and how B was sized, the books reset,
and the manual position with its open orders.

**The Data chip follows C10** (`lib/status.ts`): a feed turns red past its C10 limit (the walls at
2 min), not at the issue's first "walls 12 s" example, which C10 does not have.
