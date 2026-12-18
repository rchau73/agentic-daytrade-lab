/** The open trade, under the day's range (handoff "Flow column": side, average entry, slices,
 * stop, exits taken). It needs the bot's journal (E4), which does not exist yet. */
export function OpenTradeCard() {
  return (
    <section
      className="rounded-[var(--radius-card)] border border-line bg-surface p-3"
      aria-label="Open trade"
      data-testid="open-trade"
    >
      <h2 className="mb-1 text-[13px] font-semibold">Open trade</h2>
      <p className="font-semibold">No open trade</p>
      <p className="text-[11px] text-muted">The bot&apos;s trades show here once its journal exists (E4).</p>
    </section>
  );
}
