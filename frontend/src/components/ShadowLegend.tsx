import type { ShadowDay } from "../schema";

const pct = (value: number) => `±${value.toLocaleString("en-US", { maximumFractionDigits: 3 })} %`;

/** The marks of the Shadow lane and the tapes' S column (#182), one line each with an example.
 * The numbers are the detector's active settings, as `/api/shadow` reads them. Open by default,
 * closed on a phone. */
export function ShadowLegend({ day, open }: { day: ShadowDay | null; open: boolean }) {
  const touch = day ? pct(day.touch_pct) : "the detector's tolerance";
  const seconds = day ? `${day.delta_turn_seconds} s` : "seconds";
  return (
    <details open={open} className="mt-2 text-[12px]" data-testid="shadow-legend">
      <summary className="cursor-pointer text-muted">
        <span className="text-shadow">┃S</span> defended · <span className="text-shadow">▣</span> absorbed ·{" "}
        <span className="text-shadow">◆</span> refill · <span className="text-shadow">↺</span> delta turned ·{" "}
        <span className="text-shadow">▲</span> entry trigger · <span className="text-shadow">✕</span> stop ·{" "}
        <span className="text-shadow">◎</span> target · <span className="text-wall">⚑</span> pulled / added
      </summary>
      <ul className="mt-1 space-y-0.5 text-muted">
        <li>
          <span className="text-shadow">┃S ┃R</span> <b className="text-text">Defended level.</b> A level tested at least
          twice, rejected each time, with a flow sign. The bracket covers its tolerance ({touch}). E.g. "S 46,344 · 2
          tests · 80 · new".
        </li>
        <li>
          <span className="text-shadow">▣</span> <b className="text-text">Absorbed.</b> Sells hit the bids at the level
          hard (well above the 30 s average) and the bids held: no new low. E.g. "1.21M sold in · 540k absorbed". (A
          resistance: buys into the asks.) On the tape, ▣ marks those prints.
        </li>
        <li>
          <span className="text-shadow">◆</span> <b className="text-text">DOM refill.</b> The resting size at the level
          was hit and came back before the candle closed. E.g. "refill 182k→64k→171k" (USD).
        </li>
        <li>
          <span className="text-shadow">↺</span> <b className="text-text">Delta turned.</b> Sellers led the candle, then
          buyers took its last {seconds}. On the tape it is a line between the prints.
        </li>
        <li>
          <span className="text-shadow">▲ ✕ ◎</span> <b className="text-text">The shadow trade's prices.</b> Entry
          trigger, stop and target of the hypothetical trade. Never an order.
        </li>
        <li>
          <span className="text-shadow">▲ ▼ ⇡ ⇥</span> <b className="text-text">The shadow trade's events.</b> Entered,
          an exit with its R, breakout confirmed or no breakout (read at the partial, after the fact).
        </li>
        <li>
          <span className="text-wall">⚑</span> <b className="text-text">Pulled / added.</b> 5 BTC or more left or
          came to a level in one update, not traded. The monitor's own flag, not the detector's.
        </li>
      </ul>
    </details>
  );
}
