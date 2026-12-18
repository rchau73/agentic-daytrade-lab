"""One object that owns the corpus: reindex it, ask it. The CLI and the API both use it.

The parts are injected (embedder, store, model), so tests run it with the hashing embedder,
the in-memory store and a fake model, and production with the local model, Qdrant and the
light tier. `from_settings` is the only place that chooses the real ones.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.messages import BaseMessage
from langchain_core.runnables import Runnable

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.rag.answer import Answer, answer
from agentic_daytrade_lab.rag.chunks import SOURCES, corpus_files, load_corpus
from agentic_daytrade_lab.rag.retriever import CorpusRetriever, index
from agentic_daytrade_lab.rag.store import VectorStore

# The hashing embedder's cutoff (CI only; production uses the sentence-transformer model and
# ADL_RAG_MIN_SCORE). Raised from 0.13 to 0.14 on 2026-12-18: a word-hash collision scored the
# off-topic "Kubernetes ingress TLS" question 0.134 against a new decision file, while the weakest
# golden answer scores 0.137. The margin is thin by nature of hashing; the hit-rate guard decides.
HASHING_MIN_SCORE = 0.14
"""The hashing embedder's cut-off: golden questions' best chunks scored 0.15 to 0.53, off-topic
questions at most 0.11 (2026-12-18). Its scores are not comparable with the model's."""


@dataclass(frozen=True)
class IndexReport:
    files: int
    chunks: int


@dataclass
class RagService:
    root: Path
    embeddings: Embeddings
    store: VectorStore
    model: Runnable[Any, BaseMessage]
    k: int = 5
    min_score: float = 0.0
    sources: tuple[str, ...] = SOURCES
    retriever: CorpusRetriever = field(init=False)

    def __post_init__(self) -> None:
        self.retriever = CorpusRetriever(
            embeddings=self.embeddings, store=self.store, k=self.k, min_score=self.min_score
        )

    def reindex(self) -> IndexReport:
        chunks = load_corpus(self.root, self.sources)
        index(chunks, self.embeddings, self.store)
        return IndexReport(files=len(corpus_files(self.root, self.sources)), chunks=len(chunks))

    def ask(self, question: str) -> Answer:
        return answer(question, self.retriever, self.model)


def build_embeddings(settings: Settings) -> tuple[Embeddings, float]:
    """The configured embedder and the score cut-off that goes with it."""
    if settings.rag_embedder == "hashing":
        from agentic_daytrade_lab.rag.embeddings import HashingEmbeddings

        return HashingEmbeddings(), HASHING_MIN_SCORE
    from agentic_daytrade_lab.rag.embeddings import SentenceTransformerEmbeddings

    return SentenceTransformerEmbeddings(settings.rag_embedding_model), settings.rag_min_score


def from_settings(settings: Settings, root: Path | None = None) -> RagService:
    """The production wiring: local embeddings, Qdrant on disk, the light tier (ADR 0004).
    Needs the `rag` extra (and `rag-embed` unless the embedder is "hashing")."""
    from agentic_daytrade_lab.llm import build_tier
    from agentic_daytrade_lab.rag.qdrant_store import QdrantVectorStore

    root = root or Path.cwd()  # the repository root, like the other CLIs' data/ paths
    embeddings, min_score = build_embeddings(settings)
    path = settings.rag_index_path
    return RagService(
        root=root,
        embeddings=embeddings,
        store=QdrantVectorStore(path if path.is_absolute() else root / path),
        model=build_tier(settings.light_providers, settings),
        k=settings.rag_top_k,
        min_score=min_score,
    )
