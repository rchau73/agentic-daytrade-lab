import { useCallback, useEffect, useState } from "react";
import type { TradingMode, TradingModeView } from "../schema";
import { fetchMode, MODE_REFRESH_MS, saveMode } from "./tradingMode";

export interface TradingModeState {
  view: TradingModeView | null;
  failed: string | null;
  saving: boolean;
  set: (mode: TradingMode) => Promise<void>;
}

/** The owner's test-mode switch (#227): read on load and every 30 s, written by `set`. */
export function useTradingMode(): TradingModeState {
  const [view, setView] = useState<TradingModeView | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    function read() {
      fetchMode(abort.signal)
        .then((found) => {
          setView(found);
          setFailed(null);
        })
        .catch((error: unknown) => {
          if (!abort.signal.aborted) setFailed(error instanceof Error ? error.message : String(error));
        })
        .finally(() => {
          if (!abort.signal.aborted) timer = window.setTimeout(read, MODE_REFRESH_MS);
        });
    }
    read();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, []);
  const set = useCallback(async (mode: TradingMode) => {
    setSaving(true);
    try {
      setView(await saveMode(mode));
      setFailed(null);
    } catch (error: unknown) {
      setFailed(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  }, []);
  return { view, failed, saving, set };
}
