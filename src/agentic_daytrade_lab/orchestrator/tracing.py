"""Langfuse traces of the orchestrator's runs (#32), optional.

Off unless `ADL_LANGFUSE_PUBLIC_KEY` and `ADL_LANGFUSE_SECRET_KEY` are both set; off, nothing is
imported, nothing is sent and nothing can fail. On, every node and model call of a run is a
span in Langfuse, with its tokens, latency and outcome (self-hosted or the free cloud tier,
`ADL_LANGFUSE_BASE_URL`). Install it with the extra: `pip install -e ".[langfuse]"`.

The keys go to the Langfuse client as arguments, never through the process environment, so
another library cannot pick them up.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

from agentic_daytrade_lab.config import Settings

log = logging.getLogger(__name__)


@dataclass
class Tracing:
    """The callbacks to add to a run, and how to send what is buffered before exiting."""

    callbacks: list[BaseCallbackHandler] = field(default_factory=list)
    client: Any = None  # the Langfuse client when on

    @property
    def on(self) -> bool:
        return bool(self.callbacks)

    def bind(self, graph: Any) -> Any:
        """The graph with the callbacks on every run; the same graph when tracing is off."""
        return graph.with_config(callbacks=self.callbacks) if self.on else graph

    def flush(self) -> None:
        """Send the buffered spans (a short CLI run would exit before the background sender)."""
        if self.client is not None:
            try:
                self.client.flush()
            except Exception:  # a trace must never fail a run
                log.exception("langfuse: flush failed")


def tracing(settings: Settings) -> Tracing:
    """Langfuse when both keys are set and the extra is installed; otherwise off."""
    public, secret = settings.langfuse_public_key, settings.langfuse_secret_key
    # An empty value (`ADL_LANGFUSE_PUBLIC_KEY=` copied from .env.example) is unset too.
    if public is None or secret is None or not public.get_secret_value().strip():
        return Tracing()
    if not secret.get_secret_value().strip():
        return Tracing()
    try:
        from langfuse import Langfuse
        from langfuse.langchain import CallbackHandler
    except ImportError:
        log.warning("langfuse keys are set but the extra is not installed: tracing is off")
        return Tracing()
    try:
        client = Langfuse(
            public_key=public.get_secret_value(),
            secret_key=secret.get_secret_value(),
            base_url=settings.langfuse_base_url,
        )
        handler = CallbackHandler(public_key=public.get_secret_value())
    except Exception:
        log.exception("langfuse could not start: tracing is off")
        return Tracing()
    log.info("langfuse: tracing to %s", settings.langfuse_base_url)
    return Tracing(callbacks=[handler], client=client)
