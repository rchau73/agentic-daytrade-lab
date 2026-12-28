// The entries' flow gate (#347), read once from `GET /api/entry-gate`: the bot's ratio and
// half-life (tier 2, `trading/entries.py`), so the Flow card says whether the gate is met. The
// page never changes it; a failed read shows no gate line rather than a guessed ratio.
import { useEffect, useState } from "react";
import type { EntryGateData } from "../schema";

export async function fetchEntryGate(signal?: AbortSignal): Promise<EntryGateData> {
  const response = await fetch("/api/entry-gate", { signal });
  if (!response.ok) throw new Error(`GET /api/entry-gate: ${response.status}`);
  return (await response.json()) as EntryGateData;
}

/** The gate's settings, or null until (or unless) they are read. */
export function useEntryGate(): EntryGateData | null {
  const [gate, setGate] = useState<EntryGateData | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    fetchEntryGate(abort.signal)
      .then(setGate)
      .catch((error: unknown) => {
        if (!abort.signal.aborted) console.warn(error);
      });
    return () => abort.abort();
  }, []);
  return gate;
}
