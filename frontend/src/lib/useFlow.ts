import { useEffect, useMemo } from "react";
import { StreamConnection } from "./connection";
import { FlowStore, parseFlowMessage } from "./flow";

function flowUrl(): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/ws/flow`;
}

/** The live link to `WS /ws/flow` and its store. On each (re)connect the server sends the last
 * 5 minutes of trades and the whole book first, so nothing needs reloading here. */
export function useFlow(): FlowStore {
  // At most one redraw per animation frame, however fast the book changes (#102).
  const store = useMemo(() => new FlowStore((run) => window.requestAnimationFrame(run)), []);
  useEffect(() => {
    const connection = new StreamConnection(
      flowUrl(),
      (url) => new WebSocket(url),
      {
        onMessage: (message) => store.apply(message),
        onOpen: () => {},
        onConnecting: () => {},
        onLost: () => {},
      },
      {
        now: () => performance.now(),
        setTimeout: (fn, ms) => window.setTimeout(fn, ms),
        clearTimeout: (id) => window.clearTimeout(id as number),
      },
      parseFlowMessage,
    );
    connection.start();
    return () => connection.stop();
  }, [store]);
  return store;
}
