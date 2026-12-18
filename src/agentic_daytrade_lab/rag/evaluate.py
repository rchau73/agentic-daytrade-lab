"""Retrieval evals: a plain hit rate (no LLM, runs in CI) and Ragas (an LLM judge, opt-in).

The golden set is 15 questions, each with the one file that must come back. The hit rate is
the guard: "the expected file is in the top 5 for at least 13 of the 15". Ragas adds context
precision (are the retrieved chunks relevant, best first?) and recall (do they hold the
reference answer?), which need a judge model, so they never run in CI.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from agentic_daytrade_lab.rag.retriever import CorpusRetriever

TOP_K = 5
MIN_HITS = 13


@dataclass(frozen=True)
class GoldenQuestion:
    question: str
    expected_file: str
    reference: str  # a short true answer, for Ragas' recall


def golden_set() -> list[GoldenQuestion]:
    raw = files("agentic_daytrade_lab.rag").joinpath("golden_set.json").read_text("utf-8")
    return [GoldenQuestion(**q) for q in json.loads(raw)]


@dataclass(frozen=True)
class HitRate:
    hits: int
    total: int
    misses: list[tuple[str, str, list[str]]]  # question, expected file, files retrieved

    @property
    def rate(self) -> float:
        return self.hits / self.total if self.total else 0.0


def ranked_files(retriever: CorpusRetriever, question: str, k: int = TOP_K) -> list[str]:
    """The distinct files of the top-k chunks, best first."""
    out: list[str] = []
    for hit in retriever.store.search(retriever.embeddings.embed_query(question), k):
        if hit.chunk.file not in out:
            out.append(hit.chunk.file)
    return out


def hit_rate(retriever: CorpusRetriever, golden: list[GoldenQuestion], k: int = TOP_K) -> HitRate:
    """How many questions have their expected file among the top-k chunks.

    It reads the store directly, without the retriever's `min_score`: this measures ranking,
    and the score cut-off is a separate decision of the answer chain.
    """
    misses = []
    for q in golden:
        found = ranked_files(retriever, q.question, k)
        if q.expected_file not in found:
            misses.append((q.question, q.expected_file, found))
    return HitRate(len(golden) - len(misses), len(golden), misses)


def ragas_samples(
    retriever: CorpusRetriever,
    golden: list[GoldenQuestion],
    respond: Callable[[str], str] | None = None,
) -> list[dict[str, Any]]:
    """Ragas' single-turn rows: question, retrieved contexts, reference (and a response)."""
    rows = []
    for q in golden:
        contexts = [d.page_content for d in retriever.invoke(q.question)]
        rows.append(
            {
                "user_input": q.question,
                "retrieved_contexts": contexts,
                "reference": q.reference,
                "response": respond(q.question) if respond else q.reference,
            }
        )
    return rows


def ragas_scores(rows: list[dict[str, Any]], judge: Any, workers: int = 2) -> dict[str, float]:
    """Context precision and recall, judged by `judge` (a LangChain chat model).

    Needs the `rag-eval` extra and a reachable model, so it is opt-in (`pytest -m ragas` or
    `adl-rag eval --ragas`), never part of CI. Use the light tier: Ollama costs nothing.

    Few workers and a long timeout: Ragas' default of 16 parallel calls with 3-minute timeouts
    queues up on one local Ollama, and most precision jobs timed out (2026-12-18). A row the
    judge could not score is NaN; the means skip it, and `scored` says how many rows counted.
    """
    from ragas import EvaluationDataset, RunConfig, evaluate
    from ragas.dataset_schema import EvaluationResult
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import LLMContextPrecisionWithReference, LLMContextRecall

    llm = LangchainLLMWrapper(judge)
    result = evaluate(
        EvaluationDataset.from_list(rows),
        metrics=[LLMContextPrecisionWithReference(llm=llm), LLMContextRecall(llm=llm)],
        run_config=RunConfig(max_workers=workers, timeout=600),
        show_progress=False,
    )
    assert isinstance(result, EvaluationResult)  # not an Executor: return_executor is off
    frame = result.to_pandas()
    precision = frame["llm_context_precision_with_reference"]
    recall = frame["context_recall"]
    return {
        "context_precision": float(precision.mean()),
        "context_recall": float(recall.mean()),
        "scored": float(min(precision.notna().sum(), recall.notna().sum())),
    }
