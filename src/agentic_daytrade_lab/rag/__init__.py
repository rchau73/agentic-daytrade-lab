"""RAG corpus v0 (E6, #22): the PRD, the ADRs and the owner's decisions, searchable with citations.

The analyst agent asks "why was this rule decided?" and gets an answer that cites the file,
so a proposal never contradicts a decision the owner already made.

Pure Python lives here (chunking, the hashing embedder, the in-memory store, the retriever,
the answer chain, the hit-rate eval). The heavy pieces are optional extras, imported only by
the modules that need them: `qdrant_store` and `api` (`.[rag]`), the sentence-transformers
model (`.[rag-embed]`) and Ragas (`.[rag-eval]`). The core package imports without any of them.
"""
