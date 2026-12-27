import { useEffect, useMemo } from "react";
import { FlowLabels } from "./flowLabels";
import type { ReviewState } from "./useReview";

/** #326: the reviewed trade's flow labels, read once when its review is ready; null otherwise. */
export function useFlowLabels(review: ReviewState): FlowLabels | null {
  const data = review.state === "ready" ? review.data : null;
  const labels = useMemo(() => (data ? new FlowLabels(data.review, data.window) : null), [data]);
  useEffect(() => {
    if (!labels) return;
    const abort = new AbortController();
    void labels.load(abort.signal);
    return () => abort.abort();
  }, [labels]);
  return labels;
}
