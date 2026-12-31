"""`adl-research`: fill the research store and run the history studies.

    adl-research import BTCUSDT_5m_24mo.csv --interval 5m      # an owner's Binance spot export
    adl-research dvol --days 730                               # Deribit DVOL, 1 h, public
    adl-research trades --days 90                              # Deribit perp 30 s from trades
    adl-research trades-1s --from 2026-10-07 --to 2026-12-19   # Deribit perp 1 s from trades
    adl-research live-1s --raw-root /tmp/adl-raw --from 2026-12-18 --to 2026-12-25
                                 # 1 s bars from a copy of the live recorder's raw trades
    adl-research volatility --report docs/research/volatility-and-sigma.md
    adl-research defended-levels --report docs/research/defended-levels.md
    adl-research maker-orders --report docs/research/maker-orders.md          # #189
    adl-research weekend-sigma --report docs/research/weekend-sigma.md        # #190
    adl-research exit-merge --report docs/research/exit-merge-rule.md         # #193
    adl-research open-ranges --report docs/research/open-pct-ranges.md        # #194
    adl-research open-ranges --levels 0,1,2,3 --report docs/research/open-pct-ranges.md  # #231
    adl-research walls-rebuild                                 # #198: walls from the chains
    adl-research playbook-replay --report docs/research/playbook-replay.md   # #198
    adl-research playbook-replay --exits-per-slice --report docs/research/playbook-replay.md  # #210
    adl-research playbook-replay --pullback-slices --report docs/research/playbook-replay.md  # #222
    adl-research playbook-replay --exits-beyond-range --report docs/research/exits-beyond-range.md
                                 [--first 2026-10-07 --last 2026-12-19]                  # #246
    adl-research weak-walls --report docs/research/weak-vs-strong-walls.md      # #280
    adl-research weak-walls --walls minute --data-root <copy of data/> --first 2026-12-20 \
        --last 2026-12-26 --report docs/research/weak-vs-strong-walls.md       # #287
    adl-research htf-confluence --report docs/research/higher-timeframe-levels.md   # #296
    adl-research node-retest --report docs/research/node-retest.md                  # #303
    adl-research playbook-replay --averages-pullbacks --report docs/research/averages-pullbacks.md
                                 [--first 2026-10-07 --last 2026-12-19]                  # #262
    adl-research playbook-replay --reentry-v331 --report docs/research/averages-pullbacks.md
                                 [--first 2026-10-07 --last 2026-12-19]                  # #267
    adl-research playbook-replay --single [--negative-gamma-buys flow] \
        [--reentry-min-stop-points 50] [--runner-to-next-range] [--time-stop-all 3] \
        --first 2026-10-07 --last 2026-12-19 --report docs/research/owner-variants.md
                                 # one ReplayConfig, its config block (the 2026-12-24 variants)
    adl-research playbook-replay --single [--entry-filter --trend-min-bp 50 \
        --filter-min-net-usd 100000] [--trend-pullback-setup [--only-trend-pullback] \
        --setup-min-net-usd 150000 --rsi30-max 40 --min-stop-points 40 --arm-minutes 30] \
        --first 2026-10-07 --last 2026-12-19 --report docs/research/entry-filter.md
                                 # the owner's entry context of 2026-12-24
    adl-research playbook-replay --single --entry-model live_candle [--adverse-frac 0.25 \
        --adverse-vol-frac 0.25 --arm-candles 1] [--live-candle-all] \
        [--live-candle-breakout-market --breakout-min-net-usd 250000] \
        --first 2026-10-07 --last 2026-12-19 --report docs/research/live-candle-entry.md
                                 # the owner's 30 s entry on the running candle (1 s bars)
    adl-research playbook-replay --single [--breakout-keeps-build --favour-adds --slice-cap 3 \
        | --pullback-live [--reentries-v3-37] | --gate-window close30 | --dca both --slice-cap 3] \
        --first 2026-10-07 --last 2026-12-19 --report docs/research/slice-building.md  # #304
    adl-research playbook-replay --single --pullback-live [--intra-candle]  # #311
    adl-research playbook-replay --single --pullback-live --intra-confirm close_back  # #319
    adl-research playbook-replay --single --pullback-live --slip-refusal [--dca both] \
        [--slip-pct 0.0002] [--between-keeps-build] [--favour-until-x1]  # #327
    adl-research playbook-replay --single [--exit-fee maker] [--fee-scope slice] \
        [--first-exit-averages --first-exit-min-profit 0.0005] [--min-gap-bp 60] \
        --first 2026-10-07 --last 2026-12-19 --report docs/research/maker-exit-fees.md
                                 # the first exit's fee test, maker exit or one slice's fees
    adl-research playbook-replay --single [--fast-no-progress-s 60 --fast-no-progress-bp 5] \
        [--fast-flow-usd 150000] [--fast-tight-bp 8 --fast-release-bp 10] \
        --first 2026-10-07 --last 2026-12-19 --report docs/research/fast-exit.md  # #309
    adl-research fast-exit next | run --variant A-60-5 --sample in | report     # #309
                                 # the fast exit's runs one at a time (cached), then the report
    adl-research first-exit-target [--first 2026-10-07 --last 2026-12-19] [--variant BAND] \
        [--report-only]   # the first exit at the range's edge or a VWAP band (2026-12-28)
    adl-research entry-places [--first 2026-10-07 --last 2026-12-19] [--report-only]
                                 # where to enter inside the range (the owner, 2026-12-29)
    adl-research entry-triggers [--first 2026-10-07 --last 2026-12-19] [--report-only]
                                 # deeper arming, then a 30 s hammer/breakout (2026-12-30)
    adl-research market-open [--first 2026-05-20 --last 2026-12-19] [--source perp] \
        [--stop-bp 30] [--blackout 10] [--no-replay] [--report-only]
                                 # #374: shake-outs around the Tokyo, Europe and US opens
    adl-research direction [--first 2026-10-07 --last 2026-12-19] [--no-live] [--report-only]
                                 # were look-to-buy and look-to-sell right? (2026-12-29)
    adl-research direction-filters [--first 2026-10-07 --last 2026-12-19] [--no-live] \
        [--report-only]          # study 3: what tells the direction? (the owner, 2026-12-30)
    adl-research sigma-calibration [--sigma-dir /tmp/adl-sigma-cal/sigma/BTC] [--no-dvol-fetch]
                                 # is sigma calibrated by day type? (the owner, 2026-12-30)
    adl-research range-width [--first 2026-10-07 --last 2026-12-19] [--variant N25] \
        [--report-only]          # E5 M2: the wall ranges' width, a grid (the owner, 2026-12-30)
    adl-research dte1-walls [--first 2026-10-07 --last 2026-12-19] [--variant DTE1] \
        [--report-only]          # walls from the 1DTE chain against 0DTE (the owner, 2026-12-31)
    adl-research sweep-reclaim --report docs/research/sweep-reclaim.md       # #204
    adl-research markets --data-root data      # #217: BTC and the traditional markets, daily
    adl-research cycle --report docs/research/halving-cycle.md               # #232
    adl-research pays-fees --report docs/research/model-pays-fees.md         # #237 (ml extra)
    adl-research binance-taker --from 2020-12 --to 2026-11     # #248: taker-buy volume, public
    adl-research flow-exits --case-root /tmp/adl-case --report docs/research/flow-trailed-exits.md
    adl-research stable-walls --live-walls /tmp/walls --live-candles /tmp/candles30 \
        --first 2026-10-07 --report docs/research/stable-walls.md               # #249
    adl-research flow-labels --labels-dir /tmp/cases/flow-labels [--trade 5994544]  # #326
    adl-research flow-state --date 2026-12-27 --trade 5994517 --monitor http://127.0.0.1:8000 \
        --fetch-trades       # #325: the flow state's timeline (or --data-root, a recorder copy)
    adl-research flow-state-gate --data-root <copy of data/> --dvol-root /tmp/dvol \
        --report-json docs/research/flow-state-gate-exit.json [--trade 5994517 \
        --trade-date 2026-12-27 --monitor http://127.0.0.1:8000]  # #341: the state as gate/exit

Everything is written under `--root` (default `research-data/`, git-ignored), never `data/`.
Exports are only read.
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.deribit import DeribitPublic
from agentic_daytrade_lab.monitor.schema import TradeReview
from agentic_daytrade_lab.research import (
    averages_pullbacks,
    cross_asset,
    cycle,
    defended_levels,
    direction,
    direction_filters,
    dte1_walls,
    entry_places,
    entry_triggers,
    exit_merge,
    exits_beyond_range,
    exits_per_slice,
    fast_exit,
    first_exit_target,
    flow_exits,
    flow_labels,
    flow_state_gate,
    flow_state_replay,
    htf_confluence,
    maker_orders,
    market_open,
    node_retest,
    open_grid,
    open_ranges,
    playbook_study,
    pullback_slices,
    range_width,
    sigma_calibration,
    stable_walls_study,
    sweep_reclaim,
    vol_stops,
    volatility,
    walls_history,
    weak_walls,
    weekend_sigma,
)
from agentic_daytrade_lab.research.downloads import (
    fetch_dvol,
    http_get,
    live_seconds,
    rebuild_seconds,
    rebuild_trades,
)
from agentic_daytrade_lab.research.playbook_replay import U1, V3_37_REENTRIES, ReplayConfig
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DEFAULT_ROOT,
    DERIBIT_PERP_1S,
    DERIBIT_PERP_1S_LIVE,
    ONE_S,
    ResearchStore,
    parse_interval,
    read_export,
    validate,
)

log = logging.getLogger("adl-research")


def import_export(store: ResearchStore, path: Path, interval_label: str, source: str) -> int:
    interval = parse_interval(interval_label)
    table = read_export(path)
    check = validate(table, interval)
    print(f"{path.name}: {check.text()}")
    if not check.ok:
        print("refused: fix the export (duplicates, order or OHLC)", file=sys.stderr)
        return 1
    files = store.write_table(source, interval, table)
    print(f"wrote {len(files)} day files under {store.root}")
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="adl-research", description=__doc__.split("\n")[0])
    p.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="the research store")
    sub = p.add_subparsers(dest="command", required=True)

    imp = sub.add_parser("import", help="load an exported CSV into the store")
    imp.add_argument("csv", type=Path)
    imp.add_argument("--interval", required=True, help="30s, 5m, ...")
    imp.add_argument("--source", default=BINANCE_SPOT)

    dv = sub.add_parser("dvol", help="download Deribit's DVOL history (1 h)")
    dv.add_argument("--days", type=int, default=730)
    dv.add_argument("--currency", default="BTC")

    tr = sub.add_parser("trades", help="rebuild Deribit perpetual 30 s candles from trades")
    tr.add_argument("--days", type=int, default=90)
    tr.add_argument("--instrument", default="BTC-PERPETUAL")

    t1 = sub.add_parser(
        "trades-1s",
        help="Deribit perpetual 1 s bars (and the 30 s candles a day lacks) from public trades, "
        "a date range, resumable",
    )
    t1.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    t1.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    t1.add_argument("--instrument", default="BTC-PERPETUAL")
    t1.add_argument(
        "--min-interval",
        type=float,
        default=0.1,
        help="seconds between two requests (Deribit allows ~20 public requests a second)",
    )
    lv = sub.add_parser(
        "live-1s", help="1 s bars from a copy of the live recorder's raw trades (18/12 on)"
    )
    lv.add_argument(
        "--raw-root",
        type=Path,
        required=True,
        help="a copy of the recorder's data folder: <root>/flow/raw/instrument=.../date=...",
    )
    lv.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    lv.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    lv.add_argument("--instrument", default="BTC-PERPETUAL")
    vol = sub.add_parser("volatility", help="Study B: DVOL sigma vs realised")
    vol.add_argument("--report", type=Path)

    sw = sub.add_parser("sweep-reclaim", help="#204: a sweep beyond an extreme, fast reclaim")
    sw.add_argument("--report", type=Path)
    sw.add_argument(
        "--case-dir",
        type=Path,
        default=Path("tests/fixtures"),
        help="the monitor's recording of 2026-12-20 (the named case), replayed by the shadow",
    )

    dl = sub.add_parser("defended-levels", help="Study A: defended levels")
    dl.add_argument("--report", type=Path)
    dl.add_argument("--source", default=BINANCE_SPOT)

    for name, text in (
        ("maker-orders", "#189: maker (limit) entries and exits vs taker"),
        ("weekend-sigma", "#190: a weekend sigma factor for wall-range widths"),
        ("exit-merge", "#193: the exit merge rule vs separate steps"),
        ("open-ranges", "#194: the open's % levels as tradable ranges"),
    ):
        sp = sub.add_parser(name, help=text)
        sp.add_argument("--report", type=Path)
        if name == "open-ranges":
            sp.add_argument(
                "--no-case-fetch",
                action="store_true",
                help="do not fetch the named case's public trades (2026-12-20) from Deribit",
            )
            sp.add_argument(
                "--levels",
                default="0.5,1,1.5,2",
                help="the symmetric grid in %% (0 = the open), e.g. 0,1,2,3 (#231); the default "
                "is #194's study",
            )
    sub.add_parser("walls-rebuild", help="#198: hourly walls from the copied option chains")
    vs = sub.add_parser(
        "vol-stops-us-open",
        help="#313: volatility-scaled stops for the unified pullback rule, and the US open",
    )
    vs.add_argument("--report", type=Path)
    pr = sub.add_parser("playbook-replay", help="#198: the bot's playbook on the rebuilt walls")
    pr.add_argument("--report", type=Path)
    pr.add_argument(
        "--no-journal",
        action="store_true",
        help="do not read the monitor's journal (GET http://127.0.0.1:8000/api/journal)",
    )
    pr.add_argument(
        "--exits-per-slice",
        action="store_true",
        help="#210: only the comparison of one exit per slice with today's exits (4 replays)",
    )
    pr.add_argument(
        "--pullback-slices",
        action="store_true",
        help="#222: only the comparison of pullback slices with today's rules (4 replays)",
    )
    pr.add_argument(
        "--exits-beyond-range",
        action="store_true",
        help="#246: only the comparison of the exits with and without the entry-range filter "
        "(2 replays, C3-C5 out of the way), from --first to --last",
    )
    pr.add_argument(
        "--averages-pullbacks",
        action="store_true",
        help="#262: only the comparison of the averages as pullbacks (PRD v3.30: X1-X3 on the "
        "target side, the guard, the re-entries) with the rules before (2 replays, C3-C5 out of "
        "the way), from --first to --last",
    )
    pr.add_argument(
        "--reentry-v331",
        action="store_true",
        help="#267: only the re-entries of PRD v3.31 against v3.30 and none (3 replays, C3-C5 "
        "out of the way), from --first to --last",
    )
    pr.add_argument(
        "--single",
        action="store_true",
        help="one replay of the configuration the options below give (C3-C5 out of the way), "
        "from --first to --last, with its config block, in its own block of the report",
    )
    pr.add_argument(
        "--negative-gamma-buys",
        choices=("off", "flow"),
        default="off",
        help="with --single: 'flow' allows a buy at a put range in negative gamma when the flow "
        "gate is go with at least --negative-gamma-min-net-usd of net buying",
    )
    pr.add_argument(
        "--negative-gamma-min-net-usd",
        type=float,
        default=ReplayConfig.negative_gamma_min_net_usd,
        help="with --negative-gamma-buys flow: the net aggressive volume needed (USD)",
    )
    pr.add_argument(
        "--reentry-min-stop-points",
        type=float,
        default=None,
        help="with --single: each v3.31 re-entry's stop at least this many points from its entry",
    )
    pr.add_argument(
        "--runner-to-next-range",
        action="store_true",
        help="with --single: the last exit rests at the near edge of the range after X5's",
    )
    pr.add_argument(
        "--time-stop-all",
        type=_at_least_one,
        default=None,
        metavar="N",
        help="with --single: every slice closes at market at the N-th 30 s close after its fill "
        "when that close is not in its favour (free of it once a close is)",
    )
    pr.add_argument(
        "--entry-filter",
        action="store_true",
        help="with --single: the bot's entries only with the trend, the pullback and the flow "
        "at the decision's 5-minute close (the owner's entries of 2026-12-24)",
    )
    pr.add_argument(
        "--trend-min-bp",
        type=float,
        default=ReplayConfig.trend_min_bp,
        help="the trend the filter and the setup need: (5 m close - session VWAP) / VWAP, bp, "
        "in the trade's favour",
    )
    pr.add_argument(
        "--pullback-sma20",
        action="store_true",
        help="the pullback also needs the 5 m close beyond the SMA 20 against the trend",
    )
    pr.add_argument(
        "--filter-min-net-usd",
        type=float,
        default=ReplayConfig.filter_min_net_usd,
        help="with --entry-filter: the flow gate's net USD in the trade's favour (the meter's "
        "scale)",
    )
    pr.add_argument(
        "--trend-pullback-setup",
        action="store_true",
        help="with --single: the owner's trend-pullback entry (a 5 m arm, a 30 s RSI dip, a stop "
        "entry beyond the last 30 s candle on the flow), alongside the bot's entries",
    )
    pr.add_argument(
        "--only-trend-pullback",
        action="store_true",
        help="the trend-pullback entry alone: the bot's decisions open nothing (implies "
        "--trend-pullback-setup)",
    )
    pr.add_argument(
        "--rsi30-max",
        type=float,
        default=ReplayConfig.rsi30_max,
        help="the setup's 30 s RSI 14 dip: at most this for a buy, at least 100 - it for a sell",
    )
    pr.add_argument(
        "--setup-min-net-usd",
        type=float,
        default=ReplayConfig.setup_min_net_usd,
        help="the setup's flow: the gate go with at least this net USD (the meter's scale)",
    )
    pr.add_argument(
        "--min-stop-points",
        type=float,
        default=ReplayConfig.min_stop_points,
        help="the setup's stop at least this many points from its trigger",
    )
    pr.add_argument(
        "--arm-minutes",
        type=int,
        default=ReplayConfig.arm_minutes,
        help="the setup disarms this many minutes after it armed",
    )
    pr.add_argument(
        "--entry-model",
        choices=("closed_bar", "live_candle"),
        default=ReplayConfig.entry_model,
        help="with --single: 'live_candle' enters the v3.31 re-entries and the trend-pullback "
        "setup on the candle after the signal, read on 1 s bars (wait for a move against, a stop "
        "entry at the signal candle's close, the stop beyond the running candle's extreme)",
    )
    pr.add_argument(
        "--adverse-frac",
        type=float,
        default=ReplayConfig.adverse_frac,
        help="with --entry-model live_candle: the move against, as a share of the previous 30 s "
        "candle's range",
    )
    pr.add_argument(
        "--adverse-vol-frac",
        type=float,
        default=ReplayConfig.adverse_vol_frac,
        help="with --entry-model live_candle: the move against, at least this share of the "
        "median range of the last 20 30 s candles",
    )
    pr.add_argument(
        "--live-candle-breakout-market",
        action="store_true",
        help="with --entry-model live_candle: no move against, a market entry at the candle's "
        "close on a fresh range breakout with the flow net >= --breakout-min-net-usd",
    )
    pr.add_argument(
        "--breakout-min-net-usd",
        type=float,
        default=ReplayConfig.breakout_min_net_usd,
        help="with --live-candle-breakout-market: the flow gate's net USD in the trade's favour",
    )
    pr.add_argument(
        "--arm-candles",
        type=_at_least_one,
        default=ReplayConfig.arm_candles,
        help="with --entry-model live_candle: candles an arming works before the signal lapses "
        "(the owner: 1)",
    )
    pr.add_argument(
        "--live-candle-all",
        action="store_true",
        help="with --entry-model live_candle: the bot's first slices enter on the running candle "
        "too (their stop stays the trade's)",
    )
    pr.add_argument(
        "--pullback-live",
        action="store_true",
        help="with --single (#304 B): the pullback slices of 2026-12-20 live, not in shadow",
    )
    pr.add_argument(
        "--intra-candle",
        action="store_true",
        help="with --single (#311, PRD v3.37): the re-entries and pullback slices also armed by a "
        "touch of EMA 9 / SMA 20 inside the forming 5-minute candle, on the 1 s bars",
    )
    pr.add_argument(
        "--intra-confirm",
        choices=("none", "close_back", "close_beyond_touch"),
        default=ReplayConfig.intra_confirm,
        help="with --single (#319): the touch inside the forming candle arms only at a later 30 s "
        "close on the trade's side of the forming average (close_back), and beyond the touch "
        "bar's close (close_beyond_touch); implies --intra-candle",
    )
    pr.add_argument(
        "--slice-cap",
        type=_at_least_one,
        default=None,
        metavar="N",
        help="with --single (#304): at most N slices entered in a trade, of every kind",
    )
    pr.add_argument(
        "--breakout-keeps-build",
        action="store_true",
        help="with --single (#304 A): the breakout add does not end the build",
    )
    pr.add_argument(
        "--favour-adds",
        action="store_true",
        help="with --single (#304 A): a slice added on a trend-side pullback to EMA 9 or SMA 20, "
        "entered on 30 s as a re-entry",
    )
    pr.add_argument(
        "--dca",
        choices=("against", "both"),
        default=ReplayConfig.dca,
        help="with --single (#304 E): 'both' lets E2-E5 enter on either side of the previous fill",
    )
    pr.add_argument(
        "--gate-window",
        choices=("decayed", "close30"),
        default=ReplayConfig.gate_window,
        help="with --single (#304 D): 'close30' reads the entries' flow gate on the closing 30 s "
        "bar alone",
    )
    pr.add_argument(
        "--slip-refusal",
        action="store_true",
        help="with --single (#327): a slice whose trigger the price passed beyond its allowed "
        "slip when the order arrives is refused (#216), read on the 1 s bars",
    )
    pr.add_argument(
        "--slip-latency-s",
        type=int,
        default=ReplayConfig.slip_latency_s,
        metavar="S",
        help="with --slip-refusal: the order meets the last price S seconds after the close",
    )
    pr.add_argument(
        "--slip-pct",
        type=float,
        default=None,
        metavar="P",
        help="with --single (#327 B): the entries' allowed slip as a share of the trigger "
        "(0.0002: 0.02 %%), never under 4 ticks",
    )
    pr.add_argument(
        "--between-keeps-build",
        action="store_true",
        help="with --single (#327 C): a 5-minute 'close between the wall ranges' does not end "
        "the build",
    )
    pr.add_argument(
        "--favour-until-x1",
        action="store_true",
        help="with --single (#327 D): the zone's favour side reaches the first resting exit once "
        "a slice is in (adds in favour need --dca both)",
    )
    pr.add_argument(
        "--exit-fee",
        choices=("taker", "maker"),
        default=ReplayConfig.exit_fee,
        help="with --single: the fee the first exit's 'pays the fees' test charges the exit "
        "side; 'maker' (0 %%): the resting limit fills as maker (the owner, 2026-12-26)",
    )
    pr.add_argument(
        "--fee-scope",
        choices=("trade", "slice"),
        default=ReplayConfig.fee_scope,
        help="with --single: the first exit gains the whole trade's round trip ('trade', the "
        "bot's) or only its own slice's ('slice')",
    )
    pr.add_argument(
        "--first-exit-averages",
        action=argparse.BooleanOptionalAction,
        default=ReplayConfig.first_exit_averages,
        help="with --single: the first exit at the nearest fee-paying EMA 9 or SMA 20 (the bot's "
        "since v3.35); --no-first-exit-averages: the ladder alone",
    )
    pr.add_argument(
        "--breakout-add",
        action=argparse.BooleanOptionalAction,
        default=ReplayConfig.breakout_add,
        help="with --single: the breakout add of #210 (off since v3.35, the bot's)",
    )
    pr.add_argument(
        "--pullback-rsi",
        action=argparse.BooleanOptionalAction,
        default=ReplayConfig.pullback_rsi,
        help="with --single --pullback-live: the EMA 9 touch needs the re-entries' RSI table "
        "(v3.36, the bot's); --no-pullback-rsi: the 20/12 rule without it",
    )
    pr.add_argument(
        "--reentries-v3-37",
        action="store_true",
        help="with --single: v3.37's re-entries and pullback-slice RSI (EMA 9 RSI >= 65 / <= 35, "
        "the 1-tick 30 s stop, the time stop), the rules before U1 (PRD v3.38), for the "
        "comparison",
    )
    pr.add_argument(
        "--v3-34",
        action="store_true",
        help="with --single: v3.34's first exit (the whole trade's taker fees, the ladder) and "
        "breakout add, the old rule for the comparison; it wins over --exit-fee, --fee-scope, "
        "--first-exit-*, --breakout-add",
    )
    pr.add_argument(
        "--first-exit-min-profit",
        type=float,
        default=ReplayConfig.first_exit_min_profit,
        help="with --single: what the first exit gains beyond its fees, of the entry (0.0005 = "
        "0.05 %%)",
    )
    pr.add_argument(
        "--min-gap-bp",
        type=float,
        default=None,
        help="with --single: no new trade when the gap from the entry range to the next wall "
        "range is under this many bp",
    )
    pr.add_argument(
        "--fast-no-progress-s",
        type=_at_least_one,
        default=None,
        metavar="N",
        help="with --single (#309 A): N s after a slice's fill, an MFE under "
        "--fast-no-progress-bp closes it at market (1 s bars)",
    )
    pr.add_argument(
        "--fast-no-progress-bp", type=float, default=ReplayConfig.fast_no_progress_bp,
        help="with --fast-no-progress-s: the MFE (bp) the slice needs by then",
    )  # fmt: skip
    pr.add_argument(
        "--fast-flow-usd",
        type=float,
        default=None,
        help="with --single (#309 B): the decayed net flow against a slice (USD, the meter's "
        "scale) that closes it in its first --fast-flow-window-s",
    )
    pr.add_argument(
        "--fast-flow-window-s", type=_at_least_one, default=ReplayConfig.fast_flow_window_s,
        help="with --fast-flow-usd: the seconds after the fill the flow is read",
    )  # fmt: skip
    pr.add_argument(
        "--fast-tight-bp",
        type=float,
        default=None,
        help="with --single (#309 C): a provisional stop this many bp from a slice's fill until "
        "its MFE reaches --fast-release-bp",
    )
    pr.add_argument(
        "--fast-release-bp", type=float, default=ReplayConfig.fast_release_bp,
        help="with --fast-tight-bp: the MFE (bp) that releases the provisional stop",
    )  # fmt: skip
    pr.add_argument(
        "--u1",
        action="store_true",
        help="with --single (#313): the unified pullback rule U1 of 2026-12-27 as the base: "
        "EMA 9 RSI 50-60, no re-entry time stop, re-entry stop >= 25 bp, pullback slices live "
        "(the options below change it); since PRD v3.38 the defaults, so --pullback-live",
    )
    pr.add_argument(
        "--ema9-rsi-band",
        type=float,
        nargs=2,
        metavar=("LO", "HI"),
        default=None,
        help="with --single (#313): the EMA 9 RSI test of re-entries and pullback slices as a "
        "band, a buy LO-HI, a sell 100-HI to 100-LO",
    )
    pr.add_argument(
        "--reentry-time-stop",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="with --single (#313): the re-entries' time stop (the bot's); --no-...: none",
    )
    pr.add_argument(
        "--reentry-min-stop-bp",
        type=float,
        default=None,
        help="with --single (#313): each re-entry's stop at least this many bp from its trigger",
    )
    pr.add_argument(
        "--pullback-min-stop-bp",
        type=float,
        default=None,
        help="with --single (#313): the pullback slice's minimum stop in bp (the bot's 25)",
    )
    pr.add_argument(
        "--stop-atr",
        choices=("off", "5m", "30s"),
        default=ReplayConfig.stop_atr,
        help="with --single (#313 A): re-entry and pullback stops at least --stop-atr-k x ATR 14 "
        "(5 m or 30 s, known at the order) and beyond the 5 m touch candle",
    )
    pr.add_argument("--stop-atr-k", type=float, default=ReplayConfig.stop_atr_k)
    pr.add_argument(
        "--us-open",
        choices=("all", "only", "skip"),
        default=ReplayConfig.us_open,
        help="with --single (#313 B): new trades only in, or never in, the first "
        "--us-open-minutes after the NYSE cash open (09:30 New York)",
    )
    pr.add_argument("--us-open-minutes", type=_at_least_one, default=ReplayConfig.us_open_minutes)
    pr.add_argument(
        "--first", type=date.fromisoformat, default=playbook_study.FIRST, help="YYYY-MM-DD"
    )
    pr.add_argument(
        "--last", type=date.fromisoformat, default=playbook_study.LAST, help="YYYY-MM-DD"
    )
    fx_ = sub.add_parser("fast-exit", help="#309: the fast exit for slices that don't move")
    fx_.add_argument("action", choices=("run", "next", "report"),
                     help="run: one replay, cached; next: the next run the study needs; report: "
                     "step 1 and the tables from the cached runs")  # fmt: skip
    fx_.add_argument("--variant", default=None, help="run: baseline, A-60-5, B-150000, C-8-5...")
    fx_.add_argument("--sample", choices=("in", "out"), default="in")
    fx_.add_argument("--report", type=Path, default=Path("docs/research/fast-exit.md"))
    fe = sub.add_parser(
        "first-exit-target",
        help="the first exit at the entry range's edge or a VWAP band (the owner, 2026-12-28)",
    )
    fe.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    fe.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    fe.add_argument("--variant", action="append", choices=tuple(first_exit_target.BY_ID),
                    help="repeat to run some (BASE always runs); default: all")  # fmt: skip
    fe.add_argument("--cache", type=Path, default=None,
                    help="the cached runs (default: <root>/first-exit-target/)")  # fmt: skip
    fe.add_argument("--report", type=Path, default=Path("docs/research/first-exit-target.md"))
    fe.add_argument("--no-report", action="store_true", help="print only, write no report")
    fe.add_argument("--report-only", action="store_true", help="from the cache, no replay")
    ep = sub.add_parser(
        "entry-places",
        help="where to enter inside the range once the direction is right (2026-12-29)",
    )
    ep.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    ep.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    ep.add_argument("--live-first", type=date.fromisoformat, default=entry_places.LIVE_FIRST,
                    help="the live trades' first day (the monitor's journal)")  # fmt: skip
    ep.add_argument("--live-last", type=date.fromisoformat, default=None,
                    help="the live trades' last day (default: yesterday)")  # fmt: skip
    ep.add_argument("--cache", type=Path, default=None,
                    help="the cached run (default: <root>/entry-places/)")  # fmt: skip
    ep.add_argument("--report", type=Path, default=Path("docs/research/entry-places.md"))
    ep.add_argument("--no-report", action="store_true", help="print only, write no report")
    ep.add_argument("--report-only", action="store_true", help="from the cache, no replay")
    et = sub.add_parser(
        "entry-triggers",
        help="arm deeper in the range, then trigger slices on 30 s hammers/breakouts (2026-12-30)",
    )
    et.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    et.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    et.add_argument("--live-first", type=date.fromisoformat, default=entry_triggers.LIVE_FIRST,
                    help="the live slices' first day (the monitor's journal)")  # fmt: skip
    et.add_argument("--live-last", type=date.fromisoformat, default=None,
                    help="the live slices' last day (default: today)")  # fmt: skip
    et.add_argument("--cache", type=Path, default=None,
                    help="the cached run (default: <root>/entry-triggers/)")  # fmt: skip
    et.add_argument("--report", type=Path, default=Path("docs/research/entry-triggers.md"))
    et.add_argument("--no-report", action="store_true", help="print only, write no report")
    et.add_argument("--report-only", action="store_true", help="from the cache, no replay")
    mo = sub.add_parser(
        "market-open",
        help="#374: shake-outs around the Tokyo, Europe and US opens, and an entry blackout",
    )
    mo.add_argument(
        "--first",
        type=date.fromisoformat,
        default=None,
        help="the event study's first UTC date (default: the bars' first)",
    )
    mo.add_argument(
        "--last",
        type=date.fromisoformat,
        default=None,
        help="the event study's last UTC date (default: the bars' last)",
    )
    mo.add_argument("--replay-first", type=date.fromisoformat, default=playbook_study.FIRST)
    mo.add_argument("--replay-last", type=date.fromisoformat, default=playbook_study.LAST)
    mo.add_argument(
        "--source",
        action="append",
        choices=tuple(market_open.SOURCES),
        help="the event study's bars, repeat for both (default: perp, then spot)",
    )
    mo.add_argument(
        "--stop-bp",
        type=float,
        default=None,
        help="the stop distance (default: the median of the base replay's trades)",
    )
    mo.add_argument(
        "--blackout",
        type=_at_least_one,
        default=market_open.BLACKOUT,
        help="the replay variant's minutes either side of each open",
    )
    mo.add_argument("--no-replay", action="store_true", help="the event study alone")
    mo.add_argument(
        "--cache",
        type=Path,
        default=None,
        help="the cached replays (default: <root>/market-open-shakeout/)",
    )
    mo.add_argument("--report", type=Path, default=Path("docs/research/market-open-shakeout.md"))
    mo.add_argument("--no-report", action="store_true", help="print only, write no report")
    mo.add_argument("--report-only", action="store_true", help="the replays from the cache")
    di = sub.add_parser(
        "direction",
        help="2026-12-29: how often look-to-buy and look-to-sell were right, rule by rule",
    )
    di.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    di.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    di.add_argument("--no-live", action="store_true", help="the backtest alone")
    di.add_argument(
        "--live-url",
        default=direction.LIVE_URL,
        help="the monitor's read-only API (GET /api/journal, /api/candles)",
    )
    di.add_argument(
        "--cache",
        type=Path,
        default=None,
        help="the rows and the live fetch (default: <root>/direction/)",
    )
    di.add_argument("--report", type=Path, default=Path("docs/research/direction.md"))
    di.add_argument("--no-report", action="store_true", help="print only, write no report")
    di.add_argument("--report-only", action="store_true", help="from the cached rows")
    df = sub.add_parser(
        "direction-filters",
        help="2026-12-30: what tells the direction? trend, sigma, candles, Wyckoff, DXY, Nasdaq",
    )
    df.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    df.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    df.add_argument("--no-live", action="store_true", help="the backtest alone")
    df.add_argument("--live-url", default=direction.LIVE_URL,
                    help="the monitor's read-only API (GET only)")  # fmt: skip
    df.add_argument("--cache", type=Path, default=None,
                    help="the rows (default: <root>/direction-filters/)")  # fmt: skip
    df.add_argument("--direction-cache", type=Path, default=None,
                    help="study 1's rows (default: <root>/direction/)")  # fmt: skip
    df.add_argument("--report", type=Path, default=Path("docs/research/direction-filters.md"))
    df.add_argument("--no-report", action="store_true", help="print only, write no report")
    df.add_argument("--report-only", action="store_true", help="from the cached rows")
    sc = sub.add_parser(
        "sigma-calibration",
        help="2026-12-30: the daily sigma against what BTC realised, by day type; B3 recalibrated",
    )
    sc.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    sc.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    sc.add_argument("--sigma-dir", type=Path, default=sigma_calibration.SIGMA_COPY,
                    help="a read-only copy of data/sigma/BTC (`docker cp`)")  # fmt: skip
    sc.add_argument("--filters-cache", type=Path, default=None,
                    help="study 3's rows (default: <root>/direction-filters/)")  # fmt: skip
    sc.add_argument("--no-dvol-fetch", action="store_true",
                    help="no DVOL after the store's last hour (Deribit public API)")  # fmt: skip
    sc.add_argument("--report", type=Path, default=Path("docs/research/sigma-calibration.md"))
    sc.add_argument("--no-report", action="store_true", help="print only, write no report")
    rw = sub.add_parser(
        "range-width",
        help="E5 M2: the wall ranges' width per day type, a grid of full replays (2026-12-30)",
    )
    rw.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    rw.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    rw.add_argument("--variant", action="append", choices=tuple(range_width.BY_ID),
                    help="repeat to replay some (default: every one not cached)")  # fmt: skip
    rw.add_argument("--cache", type=Path, default=None,
                    help="the cached runs (default: <root>/range-width/)")  # fmt: skip
    rw.add_argument("--live-rows", type=Path, default=None,
                    help="study 3's live rows (default: <root>/direction-filters/)")  # fmt: skip
    rw.add_argument("--report", type=Path, default=Path("docs/research/range-width.md"))
    rw.add_argument("--no-report", action="store_true", help="print only, write no report")
    rw.add_argument("--report-only", action="store_true", help="from the cache, no replay")
    d1 = sub.add_parser(
        "dte1-walls",
        help="the walls from the 1DTE chain instead of 0DTE, two full replays (2026-12-31)",
    )
    d1.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    d1.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    d1.add_argument("--variant", action="append", choices=dte1_walls.VIDS,
                    help="repeat to replay some (default: both, when not cached)")  # fmt: skip
    d1.add_argument("--cache", type=Path, default=None,
                    help="the cached runs (default: <root>/dte1-walls/)")  # fmt: skip
    d1.add_argument("--report", type=Path, default=Path("docs/research/dte1-walls.md"))
    d1.add_argument("--no-report", action="store_true", help="print only, write no report")
    d1.add_argument("--report-only", action="store_true", help="from the cache, no replay")
    mk = sub.add_parser(
        "markets",
        help="#217: FRED (else Yahoo, #235) and gold closes, BTC's closes, correlations, regime",
    )
    mk.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="the bot's live candle store (BTC's recent closes); none: the research store only",
    )
    mk.add_argument(
        "--no-research-btc",
        action="store_true",
        help="do not read BTC's closes from the Binance 5 min research store",
    )
    cy = sub.add_parser("cycle", help="#232: the halving cycle and the ETF era, by phase")
    cy.add_argument("--report", type=Path)
    cy.add_argument(
        "--refresh", action="store_true", help="ask FRED again for every series (one request each)"
    )
    cy.add_argument("--no-fetch", action="store_true", help="never ask FRED: the stored closes")
    fe = sub.add_parser(
        "flow-exits", help="#248: the flow-trailed last target and the reversal exit, replayed"
    )
    fe.add_argument("--report", type=Path)
    fe.add_argument("--replay-from", type=date.fromisoformat, default=date(2026, 10, 7))
    fe.add_argument("--replay-split", type=date.fromisoformat, default=date(2026, 11, 26))
    fe.add_argument("--replay-to", type=date.fromisoformat, default=date(2026, 12, 19))
    fe.add_argument("--binance-from", default="2020-12", help="first month, YYYY-MM")
    fe.add_argument("--binance-split", default="2024-12", help="held out from this month")
    fe.add_argument("--binance-to", default="2026-11", help="last month, YYYY-MM")
    fe.add_argument(
        "--case-root",
        type=Path,
        default=None,
        help="a copy of the bot's data/ (candles, sigma, walls) for 2026-12-22's walkthrough",
    )
    fe.add_argument("--sample", action="store_true", help="label the results a sample")
    fe.add_argument("--no-download", action="store_true", help="the stored taker months only")
    bt = sub.add_parser(
        "binance-taker", help="#248: Binance 5 min klines with the taker-buy volume (public)"
    )
    bt.add_argument("--from", dest="first", default="2020-12", help="first month, YYYY-MM")
    bt.add_argument("--to", dest="last", default="2026-11", help="last month, YYYY-MM")
    pf = sub.add_parser(
        "pays-fees", help="#237: will this trade pay its fees? LightGBM walk-forward (ml extra)"
    )
    pf.add_argument("--report", type=Path)
    st = sub.add_parser("stable-walls", help="#249: stable rank-1 walls vs today's ranking")
    st.add_argument("--report", type=Path)
    st.add_argument(
        "--live-walls",
        type=Path,
        help="a read-only copy of the recorder's walls (/app/data/walls/BTC, `docker cp`)",
    )
    st.add_argument(
        "--live-candles",
        type=Path,
        help="a read-only copy of the recorder's 30 s candles (/app/data/candles/interval=30s)",
    )
    st.add_argument(
        "--first", type=date.fromisoformat, help="the rebuilt walls from this day (none: skip)"
    )
    st.add_argument(
        "--last", type=date.fromisoformat, help="the rebuilt walls to this day (default: the last)"
    )
    st.add_argument("--no-replay", action="store_true", help="only the switches and the lag")
    st.add_argument(
        "--fresh", action="store_true", help="forget the replays kept from an earlier run"
    )
    ww = sub.add_parser(
        "weak-walls", help="#280: a weak range with a much larger wall beyond (event study)"
    )
    ww.add_argument("--report", type=Path)
    ww.add_argument("--first", type=date.fromisoformat, help="default: 2026-10-07 (hourly)")
    ww.add_argument("--last", type=date.fromisoformat, help="default: 2026-12-19 (hourly)")
    ww.add_argument(
        "--walls",
        choices=("hourly", "minute"),
        default="hourly",
        help="hourly: the walls rebuilt from the research store's chains (#280); minute: the "
        "recorder's per-minute walls under --data-root (#287, its own report section)",
    )
    ww.add_argument(
        "--data-root", type=Path, help="--walls minute: a read-only copy of the recorder's data/"
    )
    ww.add_argument(
        "--patch-candles",
        action="store_true",
        help="--walls minute: replace the recorder's no-trade filler candles (its outages) with "
        "Deribit's public 5-minute candles (one public request)",
    )
    ww.add_argument(
        "--no-pool",
        action="store_true",
        help="--walls minute: skip pooling the hourly path's monthly days (no research store)",
    )
    hc = sub.add_parser(
        "htf-confluence", help="#296: M11 on history, 15 m / 1 h confluence and the flow"
    )
    hc.add_argument("--report", type=Path)
    hc.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    hc.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    nr = sub.add_parser(
        "node-retest", help="#303: the retest of the VPVR node with the SMA 20, the flow decides"
    )
    nr.add_argument("--report", type=Path)
    nr.add_argument("--first", type=date.fromisoformat, default=playbook_study.FIRST)
    nr.add_argument("--last", type=date.fromisoformat, default=playbook_study.LAST)
    fl = sub.add_parser("flow-labels", help="#326: the owner's flow labels of trade playbacks")
    fl.add_argument(
        "--labels-dir",
        type=Path,
        required=True,
        help="the monitor's flow-labels folder (a copy of the cases volume's flow-labels/)",
    )
    fl.add_argument("--asset", default="BTC")
    fl.add_argument("--trade", default=None, help="one trade's number only")
    fl.add_argument("--from", dest="first", type=date.fromisoformat, default=None)
    fl.add_argument("--to", dest="last", type=date.fromisoformat, default=None)
    fs = sub.add_parser(
        "flow-state", help="#325: the flow state's timeline (shadow) for trades or a whole day"
    )
    fs.add_argument("--date", required=True, help="the trades' closing day, or the day (UTC)")
    fs.add_argument("--trade", action="append", default=[], help="a bot trade number (repeat)")
    fs.add_argument("--journal-root", type=Path, help="a copy of the bot's journal root")
    fs.add_argument(
        "--monitor", help="else the local monitor's trade review, e.g. http://127.0.0.1:8000"
    )
    fs.add_argument(
        "--data-root", type=Path, help="a copy of the recorder's data/: the flow rows with the DOM"
    )
    fs.add_argument(
        "--fetch-trades",
        action="store_true",
        help="else Deribit's public trades for the windows only (no DOM)",
    )
    fg = sub.add_parser(
        "flow-state-gate", help="#341: the flow state as the gate and the exit, replayed"
    )
    fg.add_argument(
        "--data-root", type=Path, required=True,
        help="a read-only copy of the recorder's data/: 30 s candles, walls rows, flow rows",
    )  # fmt: skip
    fg.add_argument("--dvol-root", type=Path, help="a research store with the DVOL (else --root)")
    fg.add_argument("--start", type=datetime.fromisoformat, default=None,
                    help="UTC, default the recorder's first flow day at 11:00")  # fmt: skip
    fg.add_argument("--end", type=datetime.fromisoformat, default=None,
                    help="UTC, default the last 30 s candle of the copy")  # fmt: skip
    fg.add_argument("--cache", type=Path, default=None, help="a folder for the state tapes")
    fg.add_argument("--report-json", type=Path, default=None, help="the sidecar to write")
    fg.add_argument("--trade", action="append", default=[], help="a live trade (repeat)")
    fg.add_argument("--trade-date", default=None, help="the live trades' closing day (UTC)")
    fg.add_argument("--monitor", default="http://127.0.0.1:8000",
                    help="the local monitor's trade review (read only)")  # fmt: skip
    return p


def _perp_chart(public: DeribitPublic) -> "weak_walls.Chart":
    """The perpetual's 5-minute candles from Deribit's public chart data (#287's patch)."""

    def chart(start: datetime, end: datetime) -> list[Candle]:
        return public.chart(weak_walls.PERP, start, end, 5)

    return chart


def _at_least_one(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, not {n}")
    return n


def _variant_flags(args: argparse.Namespace) -> bool:
    """A --single option was given away from its default."""
    return (
        args.negative_gamma_buys != "off"
        or args.negative_gamma_min_net_usd != ReplayConfig.negative_gamma_min_net_usd
        or args.reentry_min_stop_points is not None
        or args.runner_to_next_range
        or args.time_stop_all is not None
        or args.entry_filter
        or args.trend_min_bp != ReplayConfig.trend_min_bp
        or args.pullback_sma20
        or args.filter_min_net_usd != ReplayConfig.filter_min_net_usd
        or args.trend_pullback_setup
        or args.only_trend_pullback
        or args.rsi30_max != ReplayConfig.rsi30_max
        or args.setup_min_net_usd != ReplayConfig.setup_min_net_usd
        or args.min_stop_points != ReplayConfig.min_stop_points
        or args.arm_minutes != ReplayConfig.arm_minutes
        or args.entry_model != ReplayConfig.entry_model
        or args.adverse_frac != ReplayConfig.adverse_frac
        or args.adverse_vol_frac != ReplayConfig.adverse_vol_frac
        or args.live_candle_breakout_market
        or args.breakout_min_net_usd != ReplayConfig.breakout_min_net_usd
        or args.arm_candles != ReplayConfig.arm_candles
        or args.live_candle_all
        or args.pullback_live
        or args.intra_candle
        or args.intra_confirm != ReplayConfig.intra_confirm
        or args.slice_cap is not None
        or args.breakout_keeps_build
        or args.favour_adds
        or args.dca != ReplayConfig.dca
        or args.gate_window != ReplayConfig.gate_window
        or args.slip_refusal
        or args.slip_latency_s != ReplayConfig.slip_latency_s
        or args.slip_pct is not None
        or args.between_keeps_build
        or args.favour_until_x1
        or args.exit_fee != ReplayConfig.exit_fee
        or args.fee_scope != ReplayConfig.fee_scope
        or args.first_exit_averages != ReplayConfig.first_exit_averages
        or args.first_exit_min_profit != ReplayConfig.first_exit_min_profit
        or args.breakout_add != ReplayConfig.breakout_add
        or args.pullback_rsi != ReplayConfig.pullback_rsi
        or args.v3_34
        or args.reentries_v3_37
        or args.min_gap_bp is not None
        or args.fast_no_progress_s is not None
        or args.fast_flow_usd is not None
        or args.fast_tight_bp is not None
        or args.u1
        or args.ema9_rsi_band is not None
        or args.reentry_time_stop is not None
        or args.reentry_min_stop_bp is not None
        or args.pullback_min_stop_bp is not None
        or args.stop_atr != ReplayConfig.stop_atr
        or args.stop_atr_k != ReplayConfig.stop_atr_k
        or args.us_open != ReplayConfig.us_open
        or args.us_open_minutes != ReplayConfig.us_open_minutes
    )


def single_config(args: argparse.Namespace) -> ReplayConfig:
    """The `ReplayConfig` of `--single`: the defaults and the options given, named by them."""
    cfg = ReplayConfig(
        negative_gamma_buys=args.negative_gamma_buys,
        negative_gamma_min_net_usd=args.negative_gamma_min_net_usd,
        reentry_min_stop_points=args.reentry_min_stop_points,
        runner_to_next_range=args.runner_to_next_range,
        time_stop_all=args.time_stop_all,
        entry_filter=args.entry_filter,
        trend_min_bp=args.trend_min_bp,
        pullback_sma20=args.pullback_sma20,
        filter_min_net_usd=args.filter_min_net_usd,
        trend_pullback_setup=args.trend_pullback_setup or args.only_trend_pullback,
        only_trend_pullback=args.only_trend_pullback,
        rsi30_max=args.rsi30_max,
        setup_min_net_usd=args.setup_min_net_usd,
        min_stop_points=args.min_stop_points,
        arm_minutes=args.arm_minutes,
        entry_model=args.entry_model,
        adverse_frac=args.adverse_frac,
        adverse_vol_frac=args.adverse_vol_frac,
        live_candle_breakout_market=args.live_candle_breakout_market,
        breakout_min_net_usd=args.breakout_min_net_usd,
        arm_candles=args.arm_candles,
        live_candle_all=args.live_candle_all,
        pullback=args.pullback_live or args.u1,
        intra_candle=args.intra_candle or args.intra_confirm != "none",
        intra_confirm=args.intra_confirm,
        slice_cap=args.slice_cap,
        breakout_ends_build=not args.breakout_keeps_build,
        favour_adds=args.favour_adds,
        dca=args.dca,
        gate_window=args.gate_window,
        slip_refusal=args.slip_refusal,
        slip_latency_s=args.slip_latency_s,
        slip_pct=args.slip_pct,
        between_keeps_build=args.between_keeps_build,
        favour_until_x1=args.favour_until_x1,
        exit_fee=args.exit_fee,
        fee_scope=args.fee_scope,
        first_exit_averages=args.first_exit_averages,
        first_exit_min_profit=args.first_exit_min_profit,
        breakout_add=args.breakout_add,
        pullback_rsi=args.pullback_rsi,
        min_gap_bp=args.min_gap_bp,
        fast_no_progress_s=args.fast_no_progress_s,
        fast_no_progress_bp=args.fast_no_progress_bp,
        fast_flow_usd=args.fast_flow_usd,
        fast_flow_window_s=args.fast_flow_window_s,
        fast_tight_bp=args.fast_tight_bp,
        fast_release_bp=args.fast_release_bp,
        stop_atr=args.stop_atr,
        stop_atr_k=args.stop_atr_k,
        us_open=args.us_open,
        us_open_minutes=args.us_open_minutes,
    )
    if args.reentries_v3_37:
        cfg = replace(cfg, **V3_37_REENTRIES)
    if args.u1:  # since PRD v3.38 U1's values are the defaults: it adds the pullback slices
        cfg = replace(cfg, **U1)
    if cfg.stop_atr != "off":  # the ATR floor replaces the re-entries' 25 bp (#313 A)
        cfg = replace(cfg, reentry_min_stop_bp=None)
        if args.u1:
            cfg = replace(cfg, pullback_min_stop_bp=0.0)
    vol: dict[str, Any] = {
        "ema9_rsi_band": None if args.ema9_rsi_band is None else tuple(args.ema9_rsi_band),
        "reentry_time_stop": args.reentry_time_stop,
        "reentry_min_stop_bp": args.reentry_min_stop_bp,
        "pullback_min_stop_bp": args.pullback_min_stop_bp,
    }
    cfg = replace(cfg, **{k: v for k, v in vol.items() if v is not None})
    if args.v3_34:
        cfg = cfg.v3_34()
    return replace(cfg, name=playbook_study.config_name(cfg))


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # not a line per request
    args = _parser().parse_args(argv)
    store = ResearchStore(args.root)
    now = datetime.now(UTC)
    if args.command == "import":
        return import_export(store, args.csv, args.interval, args.source)
    if args.command == "dvol":
        rows = fetch_dvol(http_get(), args.currency, now - timedelta(days=args.days), now)
        path = store.write_dvol(rows, args.currency)
        print(f"{len(rows)} hourly DVOL rows → {path}")
        return 0
    if args.command == "trades":
        yesterday = (now - timedelta(days=1)).date()
        n = rebuild_trades(store, DeribitPublic(), yesterday, args.days, args.instrument)
        print(f"{n} days written; {len(store.days('deribit-perp', timedelta(seconds=30)))} on disk")
        return 0
    if args.command == "trades-1s":
        client = DeribitPublic(min_interval=args.min_interval)
        n = rebuild_seconds(store, client, args.first, args.last, args.instrument)
        on_disk = len(store.days(DERIBIT_PERP_1S, ONE_S))
        print(f"{n} days written; {on_disk} days of 1 s bars on disk")
        return 0
    if args.command == "live-1s":
        done = live_seconds(store, args.raw_root, args.first, args.last, args.instrument)
        for d in done:
            print(f"{d.day}: {d.trades:,} trades, {d.missing:,} missing, {d.seconds:,} 1 s bars")
        print(f"{len(done)} days written to {DERIBIT_PERP_1S_LIVE}")
        return 0
    if args.command == "markets":
        summary = cross_asset.update(
            cross_asset.CrossAssetStore(args.root),
            cross_asset.http_fetch(),
            now,
            data_root=args.data_root,
            research_root=None if args.no_research_btc else args.root,
        )
        print(cross_asset.text(summary))
        return 0
    if args.command == "cycle":
        fetch = None if args.no_fetch else cross_asset.http_fetch()
        return cycle.run(store, args.report, fetch, refresh=args.refresh)
    if args.command == "binance-taker":
        n = flow_exits.download_taker(store, flow_exits.months(args.first, args.last))
        print(f"{n} days of Binance taker volume written")
        return 0
    if args.command == "flow-exits":
        plan = flow_exits.Plan(
            args.replay_from,
            args.replay_split,
            args.replay_to,
            args.binance_from,
            args.binance_split,
            args.binance_to,
            args.case_root,
            args.sample,
            download=not args.no_download,
        )
        return flow_exits.run(store, plan, args.report)
    if args.command == "fast-exit":
        if args.action == "next":
            todo = fast_exit.pending(store.root)
            print("" if todo is None else f"{todo[0]} {todo[1]}")
            return 0
        if args.action == "report":
            return fast_exit.report(store, args.report)
        if args.variant is None:
            print("fast-exit run needs --variant")
            return 2
        print(fast_exit.run_variant(store, args.variant, args.sample))
        return 0
    if args.command == "first-exit-target":
        return first_exit_target.study(
            store,
            args.first,
            args.last,
            None if args.no_report else args.report,
            args.cache or store.root / first_exit_target.KEY,
            args.variant or tuple(first_exit_target.BY_ID),
            args.report_only,
        )
    if args.command == "entry-places":
        return entry_places.study(
            store,
            args.first,
            args.last,
            None if args.no_report else args.report,
            args.cache or store.root / entry_places.KEY,
            args.report_only,
            live_first=args.live_first,
            live_last=args.live_last,
        )
    if args.command == "entry-triggers":
        return entry_triggers.study(
            store,
            args.first,
            args.last,
            None if args.no_report else args.report,
            args.cache or store.root / entry_triggers.KEY,
            args.report_only,
            live_first=args.live_first,
            live_last=args.live_last,
        )
    if args.command == "market-open":
        try:
            return market_open.study(
                store,
                None if args.no_report else args.report,
                args.cache or store.root / market_open.KEY,
                first=args.first,
                last=args.last,
                replay_first=args.replay_first,
                replay_last=args.replay_last,
                sources=args.source or tuple(market_open.SOURCES),
                stop_bp=args.stop_bp,
                blackout=args.blackout,
                replay=not args.no_replay,
                report_only=args.report_only,
            )
        except stable_walls_study.TooBusy as e:
            print(f"{e}: run it again later")
            return 3
    if args.command == "direction":
        try:
            return direction.study(
                store,
                None if args.no_report else args.report,
                args.cache or store.root / direction.KEY,
                first=args.first,
                last=args.last,
                live=not args.no_live,
                report_only=args.report_only,
                url=args.live_url,
            )
        except stable_walls_study.TooBusy as e:
            print(f"{e}: run it again later")
            return 3
    if args.command == "direction-filters":
        try:
            return direction_filters.study(
                store,
                None if args.no_report else args.report,
                args.cache or store.root / direction_filters.KEY,
                args.direction_cache or store.root / direction.KEY,
                first=args.first,
                last=args.last,
                report_only=args.report_only,
                live=not args.no_live,
                url=args.live_url,
            )
        except stable_walls_study.TooBusy as e:
            print(f"{e}: run it again later")
            return 3
    if args.command == "range-width":
        try:
            return range_width.study(
                store,
                args.first,
                args.last,
                None if args.no_report else args.report,
                args.cache or store.root / range_width.KEY,
                args.live_rows or store.root / direction_filters.KEY / "rows-live.parquet",
                args.variant,
                args.report_only,
            )
        except stable_walls_study.TooBusy as e:
            print(f"{e}: run it again later")
            return 3
    if args.command == "dte1-walls":
        try:
            return dte1_walls.study(
                store,
                args.first,
                args.last,
                None if args.no_report else args.report,
                args.cache or store.root / dte1_walls.KEY,
                store.root / range_width.KEY,
                args.variant,
                args.report_only,
            )
        except stable_walls_study.TooBusy as e:
            print(f"{e}: run it again later")
            return 3
    if args.command == "sigma-calibration":
        cache = args.filters_cache or store.root / direction_filters.KEY
        try:
            return sigma_calibration.study(
                store,
                None if args.no_report else args.report,
                cache,
                cache / "live",
                sigma_dir=args.sigma_dir,
                first=args.first,
                last=args.last,
                extend=not args.no_dvol_fetch,
            )
        except stable_walls_study.TooBusy as e:
            print(f"{e}: run it again later")
            return 3
    if args.command == "pays-fees":
        # imported here: the models need the optional `ml` extra, the rest of the CLI does not
        from agentic_daytrade_lab.research import pays_fees_model

        return pays_fees_model.run(store, args.report)
    if args.command == "stable-walls":
        return stable_walls_study.run(
            store,
            args.report,
            args.live_walls,
            args.live_candles,
            args.first,
            args.last,
            replay=not args.no_replay,
            command="adl-research " + " ".join(argv if argv is not None else sys.argv[1:]),
            fresh=args.fresh,
        )
    if args.command == "weak-walls":
        if args.walls == "minute":
            if args.data_root is None or args.first is None or args.last is None:
                print("--walls minute needs --data-root, --first and --last")
                return 2
            pool = None if args.no_pool else store
            chart = _perp_chart(DeribitPublic()) if args.patch_candles else None
            return weak_walls.run_minute(
                args.data_root, pool, args.report, args.first, args.last, chart
            )
        first = args.first or playbook_study.FIRST
        last = args.last or playbook_study.LAST
        return weak_walls.run(store, args.report, first, last)
    if args.command == "htf-confluence":
        return htf_confluence.run(store, args.report, args.first, args.last)
    if args.command == "node-retest":
        return node_retest.run(store, args.report, args.first, args.last)
    if args.command == "volatility":
        return volatility.run(store, args.report)
    if args.command == "sweep-reclaim":
        return sweep_reclaim.run(store, args.report, args.case_dir)
    if args.command == "defended-levels":
        return defended_levels.run(store, args.report, args.source)
    if args.command == "maker-orders":
        return maker_orders.run(store, args.report)
    if args.command == "weekend-sigma":
        return weekend_sigma.run(store, args.report)
    if args.command == "exit-merge":
        return exit_merge.run(store, args.report)
    if args.command == "vol-stops-us-open":
        return vol_stops.run(store, args.report)
    if args.command == "walls-rebuild":
        print(walls_history.rebuild(args.root))
        return 0
    if args.command == "playbook-replay" and (args.single or _variant_flags(args)):
        if not args.single:
            print("--negative-gamma-buys, --reentry-min-stop-points, --runner-to-next-range, "
                  "--time-stop-all, --entry-filter, --trend-pullback-setup, --entry-model and "
                  "their options "
                  "need --single")  # fmt: skip
            return 2
        return playbook_study.run_single(
            store, args.report, single_config(args), args.first, args.last
        )
    if args.command == "playbook-replay" and args.reentry_v331:
        return averages_pullbacks.run_v331(store, args.report, args.first, args.last)
    if args.command == "playbook-replay" and args.averages_pullbacks:
        return averages_pullbacks.run(store, args.report, args.first, args.last)
    if args.command == "playbook-replay" and args.exits_beyond_range:
        return exits_beyond_range.run(store, args.report, args.first, args.last)
    if args.command == "playbook-replay" and args.pullback_slices:
        return pullback_slices.run(store, args.report)
    if args.command == "playbook-replay" and args.exits_per_slice:
        return exits_per_slice.run(store, args.report)
    if args.command == "flow-labels":
        labels = flow_labels.read_labels(
            args.labels_dir, args.asset, trade=args.trade, first=args.first, last=args.last
        )
        print(flow_labels.text(labels))
        return 0
    if args.command == "playbook-replay":
        return playbook_study.run(store, args.report, fetch=not args.no_journal)
    if args.command == "flow-state":
        source = flow_state_replay.Source(args.data_root, args.fetch_trades, args.root)
        print(
            flow_state_replay.run(
                args.trade, args.date, source, args.journal_root, args.monitor, now
            )
        )
        return 0
    if args.command == "flow-state-gate":
        return _flow_state_gate(args, store)
    if args.command == "open-ranges":
        levels = open_grid.parse_levels(args.levels)
        if levels != open_ranges.PCTS:
            return open_grid.run(store, args.report, levels)
        return open_ranges.run(store, args.report, fetch_case=not args.no_case_fetch)
    return 2


def _flow_state_gate(args: argparse.Namespace, store: ResearchStore) -> int:
    """#341: the replay of the variants on the recorder's copy, then the live trades' what-if
    (their review from the local monitor, the public trades of their window: no DOM)."""
    fsg = flow_state_gate
    candles = sorted((args.data_root / "candles" / "interval=30s"
                      / f"instrument={fsg.INSTRUMENT}").glob("date=*"))  # fmt: skip
    if not candles:
        print(f"no 30 s candles under {args.data_root}")
        return 1
    first = date.fromisoformat(candles[0].name.removeprefix("date="))
    start = (args.start or datetime(first.year, first.month, first.day, 11)).replace(tzinfo=UTC)
    if args.end is not None:
        end = args.end.replace(tzinfo=UTC)
    else:
        bars = fsg.recorder_bars(args.data_root, start, start + timedelta(days=60))
        end = datetime.fromtimestamp(int(bars.t[-1]) + 30, tz=UTC)
    dvol_store = ResearchStore(args.dvol_root) if args.dvol_root else store
    inputs = fsg.load(args.data_root, store, dvol_store, start, end)
    print(f"tapes {start:%Y-%m-%d %H:%M} -> {end:%Y-%m-%d %H:%M} UTC ...", flush=True)
    tapes = fsg.tapes_for(args.data_root, start, end, args.cache)
    results = fsg.study(inputs, tapes, progress=lambda m: print(m, flush=True))
    text, sidecar = fsg.render(results, tapes, start, end)
    print(text)
    if args.trade:
        day = args.trade_date or date.today().isoformat()
        source = flow_state_replay.Source(fetch_trades=True)

        def review(trade: str) -> TradeReview:
            return flow_state_replay.review_from_monitor(args.monitor, trade, day)

        lines, live = fsg.live_trades(args.trade, review, source.seconds, _brt)
        print("\n".join(["", "### The live trades (public trades, 1 s, no DOM)", "", *lines]))
        sidecar["live_trades"] = live
    if args.report_json is not None:
        fsg.write_sidecar(args.report_json, sidecar)
    return 0


def _brt(t: datetime) -> str:
    return flow_state_replay.brt(t)


if __name__ == "__main__":
    raise SystemExit(main())
