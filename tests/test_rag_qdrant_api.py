"""Qdrant (local mode) and the HTTP API, with the hashing embedder and a fake model.

Needs the `rag` extra (CI installs it); skipped without it.
"""

from pathlib import Path

import pytest

pytest.importorskip("qdrant_client")
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from agentic_daytrade_lab.rag.answer import NOT_IN_CORPUS
from agentic_daytrade_lab.rag.chunks import Chunk, load_corpus
from agentic_daytrade_lab.rag.embeddings import HashingEmbeddings
from agentic_daytrade_lab.rag.evaluate import MIN_HITS, golden_set, hit_rate
from agentic_daytrade_lab.rag.qdrant_store import QdrantVectorStore
from agentic_daytrade_lab.rag.retriever import CorpusRetriever, index
from agentic_daytrade_lab.rag.service import HASHING_MIN_SCORE, RagService
from agentic_daytrade_lab.rag.store import InMemoryVectorStore
from tests.conftest import fake
from tests.test_rag import DAY_BOUNDARY, MIDNIGHT, ROOT


def test_qdrant_and_the_in_memory_store_rank_alike():
    chunks = load_corpus(ROOT)
    embeddings = HashingEmbeddings()
    qdrant, memory = QdrantVectorStore(), InMemoryVectorStore()
    index(chunks, embeddings, qdrant)
    index(chunks, embeddings, memory)
    assert qdrant.count() == memory.count() == len(chunks)
    query = embeddings.embed_query(MIDNIGHT)
    a, b = qdrant.search(query, 5), memory.search(query, 5)
    assert [h.chunk for h in a] == [h.chunk for h in b]
    assert [h.score for h in a] == pytest.approx([h.score for h in b], abs=1e-4)


def test_the_golden_hit_rate_holds_on_qdrant():
    store, embeddings = QdrantVectorStore(), HashingEmbeddings()
    index(load_corpus(ROOT), embeddings, store)
    retriever = CorpusRetriever(embeddings=embeddings, store=store)
    assert hit_rate(retriever, golden_set()).hits >= MIN_HITS


def test_a_reindex_replaces_the_collection_on_disk(tmp_path: Path):
    path = tmp_path / "qdrant"
    store = QdrantVectorStore(path)
    assert store.count() == 0
    assert store.search([1.0, 0.0], 3) == []
    store.replace([Chunk("a.md", "A", None, "x"), Chunk("b.md", "B", "2026-12-17", "y")],
                  [[1.0, 0.0], [0.0, 1.0]])  # fmt: skip
    store.replace([Chunk("c.md", "C", None, "z")], [[1.0, 0.0]])
    store.close()

    reopened = QdrantVectorStore(path)
    assert reopened.count() == 1
    [hit] = reopened.search([1.0, 0.0], 3)
    assert hit.chunk == Chunk("c.md", "C", None, "z")
    reopened.close()


def client(*replies: str) -> TestClient:
    from agentic_daytrade_lab.rag.api import create_app

    rag = RagService(
        root=ROOT,
        embeddings=HashingEmbeddings(),
        store=QdrantVectorStore(),
        model=fake(*replies),
        min_score=HASHING_MIN_SCORE,
    )
    return TestClient(create_app(rag))


def test_reindex_then_ask_returns_an_answer_with_citations():
    api = client("Positions stay open: 00:00 UTC closes the books, not the positions [1].")
    indexed = api.post("/reindex")
    assert indexed.status_code == 200
    assert indexed.json()["chunks"] > 50
    assert indexed.json()["files"] >= 19

    reply = api.post("/ask", json={"question": MIDNIGHT})
    assert reply.status_code == 200
    body = reply.json()
    assert "Positions stay open" in body["answer"]
    assert body["citations"][0]["file"] == DAY_BOUNDARY
    assert set(body["citations"][0]) == {"file", "heading", "date", "score"}


def test_ask_off_topic_cites_nothing():
    api = client()
    api.post("/reindex")
    body = api.post("/ask", json={"question": "Who painted the Mona Lisa?"}).json()
    assert body == {"answer": NOT_IN_CORPUS, "citations": []}


def test_ask_before_any_index_is_not_in_the_corpus():
    body = client().post("/ask", json={"question": MIDNIGHT}).json()
    assert body == {"answer": NOT_IN_CORPUS, "citations": []}


def test_an_empty_question_is_rejected():
    assert client().post("/ask", json={"question": ""}).status_code == 422
