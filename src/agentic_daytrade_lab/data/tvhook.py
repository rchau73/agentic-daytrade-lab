"""The receiver of TradingView's webhook alerts (ADR 0010, `data/tvbars.py`).

One route, `POST /tv`, behind the tunnel that gives TradingView an HTTPS address (TradingView
sends webhooks to ports 80 and 443 only). It accepts a small JSON body, checks it with
`tvbars.parse_alert` and stores the bar; `GET /healthz` answers the container's health check.
Nothing else is served: no docs, no other route, no data read back (the monitor reads the store
from the shared volume).

- **The secret** comes from `ADL_TV_WEBHOOK_TOKEN` (at least `MIN_TOKEN` characters, else the
  receiver does not start). It is never logged, nor is a body (it holds the token): a refusal
  logs its reason alone.
- **The answer says nothing useful to a stranger:** 204 for a stored bar, 400 for any refusal
  (the reason stays in our log), 413 for a body over `MAX_BODY` bytes.
- **Bounded:** a body is at most `MAX_BODY` bytes; a store write touches one day's file of one
  symbol (288 bars at most), in FastAPI's thread pool, never on the event loop.
"""

import argparse
import json
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, Request, Response
from starlette.concurrency import run_in_threadpool

from agentic_daytrade_lab.data.tvbars import MIN_TOKEN, Refused, TvStore, parse_alert

log = logging.getLogger(__name__)
MAX_BODY = 2048
TOKEN_ENV = "ADL_TV_WEBHOOK_TOKEN"


def make_app(
    store: TvStore, token: str, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
) -> FastAPI:
    """The receiver; `clock` is the shell's (tests pass their own)."""
    if len(token) < MIN_TOKEN:
        raise ValueError(f"the webhook token must have at least {MIN_TOKEN} characters")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def healthz() -> Response:
        return Response(status_code=200, content="ok", media_type="text/plain")

    @app.post("/tv")
    async def receive(request: Request) -> Response:
        size = request.headers.get("content-length")
        if size is not None and size.isdigit() and int(size) > MAX_BODY:
            log.warning("alert refused: body of %s bytes", size)
            return Response(status_code=413)
        raw = await request.body()
        if len(raw) > MAX_BODY:
            log.warning("alert refused: body of %d bytes", len(raw))
            return Response(status_code=413)
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            log.warning("alert refused: not JSON")
            return Response(status_code=400)
        result = parse_alert(body, token, clock())
        if isinstance(result, Refused):
            log.warning("alert refused: %s", result.reason)
            return Response(status_code=400)
        await run_in_threadpool(store.add, result)
        log.info(
            "bar stored: %s %s close %g",
            result.symbol,
            f"{result.start:%Y-%m-%d %H:%M}",
            result.close,
        )
        return Response(status_code=204)

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Receive TradingView's 5-minute bar alerts.")
    parser.add_argument("--root", default="data", help="the data volume (the store goes in tv/)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = os.environ.get(TOKEN_ENV, "")
    if len(token) < MIN_TOKEN:
        log.error("%s is unset or shorter than %d characters: not starting", TOKEN_ENV, MIN_TOKEN)
        return 2
    import uvicorn

    uvicorn.run(
        make_app(TvStore(Path(args.root)), token), host=args.host, port=args.port, access_log=False
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
