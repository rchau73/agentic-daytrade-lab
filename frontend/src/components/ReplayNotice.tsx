// #330: what time the DOM and the tapes show while a trade is reviewed. Without the replay (the
// review still loading, or failed) they are the live market, and say so, so they are never
// mistaken for the trade's moment.

const NOTICE = "mt-1 rounded border px-2 py-0.5 text-[12px]";

/** The live panels during a review: "LIVE: not the trade's time". */
export function LiveNotice() {
  return (
    <p role="note" className={`${NOTICE} border-warn/60 bg-warn/10 font-semibold`} data-testid="flow-live-notice">
      LIVE: not the trade&apos;s time
    </p>
  );
}
