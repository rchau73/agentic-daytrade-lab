// The Flow card under the 30 s chart (#347): the flow state (#325), which side leads the
// aggression and by how much, the big players' net, the day's range in one line, and the
// aggression meter (#113) with its controls, as the tapes and the DOM count them.
import { useSyncExternalStore, type ReactNode } from "react";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";
import { meter } from "../lib/aggression";
import type { FlowStore } from "../lib/flow";
import { bigNetText, gateText, ratioText } from "../lib/flowCard";
import type { MarketStore } from "../lib/market";
import { summarize } from "../lib/tape";
import type { EntryGateData } from "../schema";
import { DayRangeLine } from "./DayRangeCard";
import { FlowStateChip } from "./FlowStateChip";

export function FlowCard({
  flow,
  market,
  minBtc,
  halfLife,
  bigMin,
  aggregate,
  aggression,
  gate,
  grip,
}: {
  /** The flow the tapes and the DOM show: live, or the trade's replay (#330). */
  flow: FlowStore;
  market: MarketStore;
  /** The aggression meter's lower filter, BTC. */
  minBtc: number;
  halfLife: number;
  /** The big players' tape filter, BTC. */
  bigMin: number;
  aggregate: boolean;
  /** The aggression meter (components/Tape.tsx), placed here. */
  aggression: ReactNode;
  /** The entries' gate (`GET /api/entry-gate`); null: not read, no gate line. */
  gate: EntryGateData | null;
  /** The panel's move handle (#156), beside the flow state. */
  grip?: ReactNode;
}) {
  useSyncExternalStore(flow.subscribe, () => flow.revision);
  const m = meter(flow.prints, minBtc, halfLife, flow.serverNow);
  // the gate reads its own meter: every print, the bot's half-life (not the page's filter)
  const gm = gate ? meter(flow.prints, 0, gate.half_life_s, flow.serverNow) : null;
  const big = summarize(flow.prints, bigMin, flow.serverNow, aggregate);
  const leads = m.buy > m.sell ? "text-up-text" : m.sell > m.buy ? "text-down-text" : "text-muted";
  return (
    <section className="flex min-w-0 flex-col gap-1.5" aria-label="Flow" data-testid="flow-card">
      <div className="flex items-start gap-1">
        <div className="min-w-0 flex-1">
          <FlowStateChip store={market} />
        </div>
        <HelpLink to={helpLink("reading-flow#flow-card")} name="the Flow card" align="right" />
        {grip}
      </div>
      <div className="flex flex-col gap-0.5 rounded-[var(--radius-card)] border border-line bg-surface px-3 py-1.5 text-[12px] tabular-nums">
        <p className="flex flex-wrap gap-x-2">
          <span className="font-semibold">Aggression</span>
          <span className={leads} data-testid="flow-ratio" title={`Decayed aggression, half-life ${halfLife} s, prints ≥ ${minBtc} BTC`}>
            {flow.connected ? ratioText(m) : "Waiting for the flow stream…"}
          </span>
        </p>
        {gate && gm && flow.connected && (
          <p
            className={gm.buy > 0 || gm.sell > 0 ? "text-text" : "text-muted"}
            data-testid="flow-gate"
            title={`The entries' flow gate (the bot's, read only): one side's decayed aggression at least ${gate.min_ratio}× the other's, half-life ${gate.half_life_s} s, every print`}
          >
            {gateText(gm, gate.min_ratio)}
          </p>
        )}
        <p className={big.net > 0 ? "text-up-text" : big.net < 0 ? "text-down-text" : "text-muted"} data-testid="flow-big-net">
          {bigNetText(big, bigMin)}
        </p>
        <DayRangeLine store={market} />
      </div>
      {aggression}
    </section>
  );
}
