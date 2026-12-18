"""FastAPI: `POST /ask` (an answer and its citations) and `POST /reindex`. Needs the `rag` extra.

Both are POST: /reindex changes state, and /ask carries a free-text question that does not
belong in a URL or an access log.
"""

from dataclasses import asdict

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from agentic_daytrade_lab.rag.service import RagService


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class CitationOut(BaseModel):
    file: str
    heading: str
    date: str | None
    score: float


class AskResponse(BaseModel):
    answer: str
    citations: list[CitationOut]


class ReindexResponse(BaseModel):
    files: int
    chunks: int


def create_app(service: RagService) -> FastAPI:
    app = FastAPI(title="Agentic Day-Trade Lab: RAG corpus", version="0")

    # Embedding and the model call block; a thread keeps the event loop free.
    @app.post("/ask")
    async def ask(request: AskRequest) -> AskResponse:
        result = await run_in_threadpool(service.ask, request.question)
        return AskResponse(
            answer=result.text, citations=[CitationOut(**asdict(c)) for c in result.citations]
        )

    @app.post("/reindex")
    async def reindex() -> ReindexResponse:
        report = await run_in_threadpool(service.reindex)
        return ReindexResponse(files=report.files, chunks=report.chunks)

    return app
