# 0DTE Walls and Wall Ranges

## Overview
Every minute, 0DTE (zero days to expiration) put and call walls, along with their secondary levels, gamma flip, and overall gamma regime, are computed for the bot's configured asset from open interest and mark IV (ported from `optionsBot` Go implementation).

## Rules
- **One asset per bot**: Configured via `ADL_ASSET` (default: `BTC`). Walls are only computed and recorded for this asset.
- **No 0DTE chain**: If today has no 0DTE options for the asset, no walls are calculated, and the reason is logged.
- **Wall ranges**: Default half-width is ±1.25% (configurable via `ADL_WALL_HALF_WIDTH_PCT`).
  - Example: A put wall at 40,000 yields a range of 39,500 to 40,500.
- **Storage**: Appended every minute to Parquet at `data/walls/{asset}/{YYYY-MM-DD}.parquet`.

## CLI Usage

### Coverage Report
To view historical 0DTE open interest coverage from optionsBot storage:
```bash
adl-walls coverage --asset BTC --root data/optionsbot
```
