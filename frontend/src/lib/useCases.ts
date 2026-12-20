import { useCallback, useEffect, useState } from "react";
import type { CaseList } from "../schema";
import { fetchCases } from "./cases";

export interface CasesRead {
  /** The journal as last read; null until the first read answers. */
  list: CaseList | null;
  /** Why the last read failed; null once one works. */
  failed: string | null;
  /** Read again (after a save, an edit or a delete). */
  reload: () => void;
}

/** The owner's cases (#203), read once and again after each change. Shared by the charts (the
 * ★ markers) and the Research page (the list). */
export function useCases(): CasesRead {
  const [state, setState] = useState<{ list: CaseList | null; failed: string | null }>({ list: null, failed: null });
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => {
    const abort = new AbortController();
    fetchCases(abort.signal)
      .then((list) => setState({ list, failed: null }))
      .catch((error: unknown) => {
        if (abort.signal.aborted) return;
        console.warn(error);
        setState((current) => ({ ...current, failed: error instanceof Error ? error.message : String(error) }));
      });
    return () => abort.abort();
  }, [attempt]);
  return { ...state, reload };
}
