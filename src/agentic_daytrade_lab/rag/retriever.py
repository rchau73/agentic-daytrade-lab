"""Index the corpus, and retrieve it through a LangChain retriever (top-k, with the source path).

Being a `BaseRetriever` lets the corpus plug into any LangChain chain or LangGraph node, and
Ragas, as a standard component, while the store behind it stays swappable (`VectorStore`).
"""

from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict

from agentic_daytrade_lab.rag.chunks import Chunk
from agentic_daytrade_lab.rag.store import Hit, VectorStore

DEFAULT_K = 5


def index(chunks: Sequence[Chunk], embeddings: Embeddings, store: VectorStore) -> int:
    """Embed every chunk and rebuild the store with them. Returns the number of chunks."""
    vectors = embeddings.embed_documents([c.embed_text for c in chunks]) if chunks else []
    store.replace(chunks, vectors)
    return len(chunks)


def to_document(hit: Hit) -> Document:
    chunk = hit.chunk
    return Document(
        page_content=chunk.text,
        metadata={
            "source": chunk.file,
            "heading": chunk.heading,
            "date": chunk.date,
            "score": hit.score,
        },
    )


class CorpusRetriever(BaseRetriever):
    """Top-k chunks for a question, dropping those below `min_score`.

    `min_score` is what lets the answer chain say "not in the corpus" without asking a model:
    when nothing is close enough there is nothing to cite. Its value depends on the embedder
    (cosine scores of different models are not comparable), so it is set with it.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    embeddings: Embeddings
    store: Any  # a VectorStore; a Protocol is not a type pydantic can validate
    k: int = DEFAULT_K
    min_score: float = 0.0

    def hits(self, query: str) -> list[Hit]:
        store: VectorStore = self.store
        found = store.search(self.embeddings.embed_query(query), self.k)
        return [h for h in found if h.score >= self.min_score]

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        return [to_document(h) for h in self.hits(query)]
