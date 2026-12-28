// "Manual ▾" on the 30 s chart (#347): the manual toolbar (#270) behind one button. While the bot
// has a trade the button is greyed out and says why beside it; a manual order is refused then
// anyway (`controls`, lib/manual.ts). The toolbar stays mounted while the menu is closed, so an
// armed Buy or Sell keeps working on the chart and Esc still disarms it. A bot trade the owner
// took over (PRD E9) opens it (Flatten), and after a change to it the optional reason asks here,
// beside the button, where a drag on the chart can see it.
import { useCallback, useState, useSyncExternalStore } from "react";
import { BOT_BUSY, controls } from "../lib/manual";
import type { ManualDesk } from "../lib/manualDesk";
import type { MarketStore } from "../lib/market";
import { ManualToolbar } from "./Manual";
import { Popover } from "./Popover";
import { ChangeReason } from "./TakeOver";

export function ManualMenu({ desk, store, streamLive }: { desk: ManualDesk; store: MarketStore; streamLive: boolean }) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const state = useSyncExternalStore(store.subscribe, () => store.manual);
  const snap = useSyncExternalStore(desk.subscribe, desk.snapshot);
  const allowed = controls(state, streamLive);
  const busy = allowed.orders === BOT_BUSY && !state?.trade;
  const manualOpen = !!state?.trade && state.trade.open > 0;
  const takenOver = !!state?.taken_over;
  if (busy && open) setOpen(false);
  return (
    <span className="flex items-center gap-1.5">
      {snap.armed && (
        <span className="text-[12px] text-info" data-testid="manual-armed-chip">
          {snap.armed === "buy" ? "Buy" : "Sell"} armed · Esc
        </span>
      )}
      <ChangeReason desk={desk} />
      {busy && (
        <span className="text-[12px] text-muted" data-testid="manual-menu-reason">
          Manual off: {BOT_BUSY}
        </span>
      )}
      <Popover
        open={open}
        onOpen={() => setOpen(true)}
        onClose={close}
        testId="manual-menu"
        panelLabel="Manual trading"
        align="right"
        width="w-[560px]"
        disabled={busy}
        buttonTitle={busy ? `Manual orders disabled: ${BOT_BUSY}` : "Buy, Sell, at market, Flatten"}
        buttonClass="inline-flex min-h-[28px] items-center gap-1 rounded-full border border-line px-2.5 text-[12px] text-text hover:bg-line/60 disabled:cursor-not-allowed disabled:opacity-40"
        button={
          <>
            {manualOpen && (
              <strong
                className={`rounded-sm px-1 text-[10px] tracking-wide text-bg ${takenOver ? "bg-warn" : "bg-entry"}`}
                data-testid="manual-menu-badge"
              >
                {takenOver ? "TAKEN OVER" : "MANUAL"}
              </strong>
            )}
            Manual <span aria-hidden>▾</span>
          </>
        }
      >
        <ManualToolbar desk={desk} store={store} streamLive={streamLive} />
      </Popover>
    </span>
  );
}
