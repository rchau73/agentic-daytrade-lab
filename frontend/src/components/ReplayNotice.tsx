// #330: what time the DOM and the tapes show while a trade is reviewed. Without the replay (the
// review still loading, or failed) they are the live market, and say so, so they are never
// mistaken for the trade's moment; with it, the replay's state.
import { useSyncExternalStore } from "react";
import type { ReplayFlow } from "../lib/replayFlow";

const NOTICE = "mt-1 rounded border px-2 py-0.5 text-[12px]";

/** The live panels during a review: "LIVE: not the trade's time". */
export function LiveNotice() {
  return (
    <p role="note" className={`${NOTICE} border-warn/60 bg-warn/10 font-semibold`} data-testid="flow-live-notice">
      LIVE: not the trade&apos;s time
    </p>
  );
}

/** The replayed panels (#330): what the recorded book and trades show at the playback time. */
export function ReplayNotice({ replay, panel }: { replay: ReplayFlow; panel: "dom" | "tape" }) {
  const view = useSyncExternalStore(replay.subscribe, () => replay.view);
  const missing = useSyncExternalStore(view.store.subscribe, () => replay.bookMissing);
  const text = (() => {
    switch (view.status) {
      case "loading":
        return "Replay: loading the recorded book and trades…";
      case "error":
        return "Replay: could not load the recorded book and trades; trying again";
      case "unrecorded":
        return "No recorded book for this time";
      case "ready":
        return panel === "dom" && missing
          ? "Replay: the book of this second was not recorded"
          : "Replay: recorded at the playback time";
    }
  })();
  const warn = view.status !== "ready" || (panel === "dom" && missing);
  return (
    <p
      role="note"
      className={`${NOTICE} ${warn ? "border-warn/60 bg-warn/10" : "border-info/60 bg-info/10"}`}
      data-testid="flow-replay-notice"
      data-status={view.status}
    >
      {text}
    </p>
  );
}
