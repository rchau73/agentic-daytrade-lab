# 0009. RAG stack: local embeddings, Qdrant local mode behind an interface, a fake embedder in CI

- Status: Accepted
- Date: 2026-12-18

## Context

The improvement loop (E6) must check every proposal against the owner's recorded decisions, so it needs a corpus it can ask "why was this rule decided?" and an answer that cites the file (#22).
The project runs on free tools on one laptop (ADR 0004), and CI must stay fast, never call a network or a paid model, and never download a model on each run.

## Options

| | For | Against |
|---|---|---|
| **sentence-transformers, all-MiniLM-L6-v2** (chosen) | Local, free, 90 MB, fast on CPU and Apple MPS; 14 of 15 golden questions hit in the top 5 | Needs PyTorch (hundreds of MB): too heavy to install in every CI run |
| Ollama embeddings (e.g. nomic-embed-text) | Already running for the light tier | A server must be up for every index and every test |
| A hosted embeddings API | Strong models | An account, a key, cost or quota, and the documents leave the machine |
| **Qdrant, local mode** (chosen) | No server: a folder on disk, or memory in tests; the same client talks to a Qdrant server later | One process holds the folder's lock at a time |
| pgvector | One database with the journal later | A Postgres server to run before anything works |
| Chroma, FAISS | Popular, simple | No clearer gain; FAISS keeps no payloads |

## Decision

- **Embeddings:** all-MiniLM-L6-v2 through sentence-transformers, behind LangChain's `Embeddings` interface (`rag/embeddings.py`).
- **Store:** Qdrant in local mode, behind our own `VectorStore` protocol (`rag/store.py`: `replace`, `search`, `count`), so pgvector can replace it without touching the retriever, the answer chain or the API.
- **Retrieval:** a LangChain `BaseRetriever` returning the top 5 chunks with their file, heading, date and score; chunks below a cut-off score are dropped, so an off-topic question is "not in the corpus" without a model call.
- **Answers:** the light tier (ADR 0004). A reply must cite a retrieved chunk by number; this is checked in code, with one retry, else the answer is "not in the corpus".
- **CI:** a deterministic hashing embedder (a bag of words and word pairs, no model) stands in for the model, with the in-memory store or Qdrant in memory, and a fake answer model. The golden hit rate (13 of 15 in the top 5) is guarded on it. The real model's hit rate (`pytest -m embeddings`) and Ragas, which needs an LLM judge (`pytest -m ragas`), are opt-in and run locally.
- **Packaging:** extras by weight: `rag` (Qdrant, FastAPI, uvicorn; installed in CI), `rag-embed` (sentence-transformers), `rag-eval` (Ragas). The core package imports without any of them.

## Consequences

- CI tests the whole pipeline in seconds, and pays a few seconds to install `rag`; it never installs PyTorch or downloads a model.
- CI's hit rate measures the chunking, the golden set and the plumbing, not the semantic model: a regression that only the real model would show is caught by the opt-in eval, run before changing the model, the chunking or the corpus layout.
- Cut-off scores are per embedder (0.3 for MiniLM, 0.13 for hashing), measured on the golden set and three off-topic questions on 2026-12-18. They are starting values to recalibrate when the corpus grows.
- Reindexing rebuilds the collection: simple and exact for hundreds of chunks; incremental indexing waits until the journal makes the corpus large.
