"""Opt-in evals of the real stack. Not run by default, never in CI.

    pip install -e ".[dev,rag,rag-embed,rag-eval]"
    adl-rag index                  # downloads all-MiniLM-L6-v2 once (~90 MB) into the HF cache
    pytest -m embeddings           # the golden hit rate on the real model, offline
    pytest -m ragas                # Ragas context precision/recall, judged by the light tier

The embeddings tests run with HF_HUB_OFFLINE=1, so they read the cache and never download;
without the cached model they skip. The Ragas test needs the light tier reachable
(`ollama serve`, or GROQ_API_KEY), which is why it can never be part of CI.
"""

import os

import pytest

from agentic_daytrade_lab.rag.chunks import load_corpus
from agentic_daytrade_lab.rag.evaluate import MIN_HITS, golden_set, hit_rate
from agentic_daytrade_lab.rag.retriever import CorpusRetriever, index
from agentic_daytrade_lab.rag.store import InMemoryVectorStore
from tests.test_rag import DAY_BOUNDARY, MIDNIGHT, OFF_TOPIC, ROOT


@pytest.fixture(scope="module")
def model_retriever() -> CorpusRetriever:
    # The cache or nothing: a test never downloads. Set before huggingface_hub is imported,
    # which reads it once.
    os.environ["HF_HUB_OFFLINE"] = "1"
    pytest.importorskip("sentence_transformers")
    from agentic_daytrade_lab.config import Settings
    from agentic_daytrade_lab.rag.embeddings import SentenceTransformerEmbeddings

    settings = Settings(_env_file=None)
    try:
        embeddings = SentenceTransformerEmbeddings(settings.rag_embedding_model)
    except OSError as e:
        pytest.skip(f"model not in the local cache (run `adl-rag index` once): {e}")
    store = InMemoryVectorStore()
    index(load_corpus(ROOT), embeddings, store)
    return CorpusRetriever(embeddings=embeddings, store=store, min_score=settings.rag_min_score)


@pytest.mark.embeddings
def test_the_golden_hit_rate_holds_on_the_real_model(model_retriever):
    result = hit_rate(model_retriever, golden_set())
    print(f"real model hit rate: {result.hits}/{result.total}", result.misses)
    assert result.hits >= MIN_HITS, result.misses


@pytest.mark.embeddings
def test_the_real_model_ranks_the_day_boundary_decision_first(model_retriever):
    assert model_retriever.invoke(MIDNIGHT)[0].metadata["source"] == DAY_BOUNDARY


@pytest.mark.embeddings
@pytest.mark.parametrize("question", OFF_TOPIC)
def test_the_real_models_cut_off_drops_off_topic_questions(model_retriever, question):
    assert model_retriever.invoke(question) == []


@pytest.mark.embeddings
def test_every_golden_question_clears_the_real_models_cut_off(model_retriever):
    for q in golden_set():
        assert model_retriever.invoke(q.question), q.question


@pytest.mark.ragas
def test_ragas_context_precision_and_recall(model_retriever):
    pytest.importorskip("ragas")
    from agentic_daytrade_lab.config import Settings
    from agentic_daytrade_lab.llm import build_tier
    from agentic_daytrade_lab.rag.evaluate import ragas_samples, ragas_scores

    settings = Settings()
    judge = build_tier(settings.light_providers, settings)
    scores = ragas_scores(ragas_samples(model_retriever, golden_set()), judge)
    print("ragas:", scores)
    # A floor, not a target: v0 records the baseline, and a later story tightens it.
    assert scores["scored"] >= 12, "the judge could not score most rows: a bigger judge?"
    assert scores["context_recall"] >= 0.5
    assert scores["context_precision"] >= 0.3
