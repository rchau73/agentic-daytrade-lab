import { useEffect, useMemo } from "react";
import { AccountStore, parseAccountMessage } from "./account";
import { StreamConnection } from "./connection";

/** `/ws/account` sends every 5 s: three missed rounds is a dead link. */
export const ACCOUNT_SILENCE_MS = 15_000;

function accountUrl(): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/ws/account`;
}

/** The live link to `WS /ws/account` (#30) and its store. The server sends its latest messages
 * on each (re)connect, so nothing needs reloading here. */
export function useAccount(): AccountStore {
  const store = useMemo(() => new AccountStore(), []);
  useEffect(() => {
    const connection = new StreamConnection(
      accountUrl(),
      (url) => new WebSocket(url),
      {
        onMessage: (message) => store.apply(message),
        onOpen: () => store.setLink({ state: "open" }),
        onConnecting: (attempt) => {
          if (attempt === 0) store.setLink({ state: "connecting" });
        },
        onLost: () => store.setLink({ state: "lost" }),
      },
      {
        now: () => performance.now(),
        setTimeout: (fn, ms) => window.setTimeout(fn, ms),
        clearTimeout: (id) => window.clearTimeout(id as number),
      },
      parseAccountMessage,
      ACCOUNT_SILENCE_MS,
    );
    connection.start();
    return () => connection.stop();
  }, [store]);
  return store;
}
