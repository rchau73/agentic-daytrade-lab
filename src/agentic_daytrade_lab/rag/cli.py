"""`adl-rag`: index the corpus, ask it, serve it, measure it. Run from the repository root.

adl-rag index                        # rebuild the Qdrant index under data/rag/
adl-rag ask "what happens at 00:00 UTC to open positions?"
adl-rag serve --port 8000            # POST /ask, POST /reindex
adl-rag eval                         # hit rate of the golden set (no LLM)
adl-rag eval --ragas                 # plus Ragas, judged by the light tier (needs a model)

ADL_RAG_EMBEDDER=hashing runs without PyTorch (the dependency-free embedder the tests use).
"""

import argparse
import logging
import sys

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.rag.service import RagService, from_settings


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    # Our own INFO lines only: the model libraries log every Hugging Face request at INFO.
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("agentic_daytrade_lab").setLevel(logging.INFO)
    settings = Settings()
    service = from_settings(settings)
    if args.command == "index":
        report = service.reindex()
        print(f"indexed {report.chunks} chunks from {report.files} files")
        return 0
    if args.command == "ask":
        return ask(service, args.question)
    if args.command == "eval":
        return evaluate(service, settings, args.ragas)
    return serve(service, args.host, args.port)


def ask(service: RagService, question: str) -> int:
    if service.store.count() == 0:
        service.reindex()
    result = service.ask(question)
    print(result.text)
    for c in result.citations:
        print(f"  - {c.file} — {c.heading} ({c.date or 'no date'}, score {c.score:.2f})")
    return 0


def evaluate(service: RagService, settings: Settings, with_ragas: bool) -> int:
    from agentic_daytrade_lab.rag.evaluate import MIN_HITS, golden_set, hit_rate

    service.reindex()
    golden = golden_set()
    result = hit_rate(service.retriever, golden)
    print(f"hit rate (top 5): {result.hits}/{result.total} (guard: {MIN_HITS})")
    for question, expected, found in result.misses:
        print(f"  miss: {question!r}: expected {expected}, got {found}")
    if with_ragas:
        from agentic_daytrade_lab.llm import build_tier
        from agentic_daytrade_lab.rag.evaluate import ragas_samples, ragas_scores

        judge = build_tier(settings.light_providers, settings)
        scores = ragas_scores(ragas_samples(service.retriever, golden), judge)
        for name, value in scores.items():
            print(f"{name}: {value:.3f}" if name != "scored" else f"scored rows: {value:.0f}")
    return 0 if result.hits >= MIN_HITS else 1


def serve(service: RagService, host: str, port: int) -> int:
    import uvicorn

    from agentic_daytrade_lab.rag.api import create_app

    if service.store.count() == 0:
        service.reindex()
    uvicorn.run(create_app(service), host=host, port=port)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="adl-rag", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="rebuild the index from docs/product and docs/adr")
    ask_parser = sub.add_parser("ask", help="answer a question with citations")
    ask_parser.add_argument("question")
    serve_parser = sub.add_parser("serve", help="run the HTTP API")
    serve_parser.add_argument("--host", default="127.0.0.1")  # local only unless asked
    serve_parser.add_argument("--port", type=int, default=8000)
    eval_parser = sub.add_parser("eval", help="golden-set hit rate, optionally Ragas")
    eval_parser.add_argument("--ragas", action="store_true", help="also run Ragas (LLM judge)")
    return parser


if __name__ == "__main__":
    sys.exit(main())
