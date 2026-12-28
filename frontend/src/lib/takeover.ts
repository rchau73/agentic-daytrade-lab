// Taking over a bot trade (PRD E9 "Taking over a bot trade", decision 2026-12-28): the page's pure
// rules. While Auto is off, the open bot trade shows Take over; its confirmation says what
// changes and asks for a reason (a pick list and an optional note). After it, the trade's stops
// and targets are the owner's lines on the charts (the manual desk's), and each change may be
// followed by an optional reason, one line, skippable: a reason never holds an action back.
// No DOM, no fetch.
import type { ManualStateData, OpenTradeData, TakenOverData, TakeoverChange, TakeoverReason } from "../schema";
import { hhmm, ZONE_LABEL } from "./time";

/** The pick list, in the bot's words (`TakeoverReason`). */
export const TAKEOVER_REASONS: readonly TakeoverReason[] = [
  "stop too far",
  "target too far",
  "flow turned against",
  "news",
  "other",
];

/** The free text beside a reason, at most this many characters (`TAKEOVER_NOTE_MAX`). */
export const TAKEOVER_NOTE_MAX = 200;

/** What the confirmation says (the bot journals the same words). */
export function consequence(tradeId: string): string {
  return (
    `The bot stops managing trade #${tradeId}: no stop moves, exits, slices or re-entries. ` +
    "You manage it as a manual trade. It stays in the bot's book, marked taken over."
  );
}

/** "Taken over at 10:05 BRT". */
export function takenOverAt(at: string): string {
  return `Taken over at ${hhmm(at)} ${ZONE_LABEL}`;
}

/** "Taken over at 10:05 BRT · stop too far · the stop was 450 points away". */
export function takenOverText(taken: TakenOverData): string {
  return [takenOverAt(taken.at), taken.reason, taken.note].filter(Boolean).join(" · ");
}

/** The note as sent: trimmed, at most `TAKEOVER_NOTE_MAX` characters, null when empty. */
export function noteOf(raw: string): string | null {
  const text = raw.trim().slice(0, TAKEOVER_NOTE_MAX);
  return text === "" ? null : text;
}

/** The Take over button on the open bot trade: shown only while Auto is off and the bot holds a
 * trade it still manages; `disabled` says why it cannot go now (the bot's own reason). */
export interface TakeOverView {
  tradeId: string;
  disabled: string | null;
  consequence: string;
}

export function takeOverView(
  state: ManualStateData | null | undefined,
  trade: OpenTradeData | null | undefined,
): TakeOverView | null {
  if (!state || !trade || !state.bot_trade_open || state.taken_over) return null;
  if (state.auto.on) return null;
  const disabled = state.stale
    ? "the bot is not running: its state is older than 5 s"
    : state.take_over_ready
      ? null
      : (state.take_over_refusal ?? "the bot cannot hand the trade over now");
  return { tradeId: trade.trade_id, disabled, consequence: consequence(trade.trade_id) };
}

/** The taken-over trade's badge: null when none is taken over, or it is another trade's. */
export function takenOverBadge(state: ManualStateData | null | undefined, tradeId: string | null | undefined): string | null {
  const taken = state?.taken_over;
  if (!taken || (tradeId && taken.trade_id !== tradeId)) return null;
  return takenOverText(taken);
}

/** A change just made to a taken-over trade, which an optional reason may follow. */
export interface ReasonAsk {
  change: TakeoverChange;
  order: string | null;
  /** "Moved the stop to 43,300", as the prompt says it. */
  what: string;
}
