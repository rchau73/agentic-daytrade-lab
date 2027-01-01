"""Manual trading's API (#269, PRD E9 "Manual trading", C13): the monitor relays, the bot trades.

    GET  /api/manual/session   the page's token for the POSTs below (a new one per page load)
    GET  /api/manual/state     the manual desk: orders, position, manual book, auto switch, and
                               why the controls are disabled (also `manual_state` on /ws/market),
                               and the bot's own resting orders (`bot_orders` on /ws/market, sent
                               when they change)
    POST /api/manual/order     {"side": "buy", "price": 47100} or {"side": "sell", "market": true}
    POST /api/manual/move      {"order": "<label>", "price": 47050}
    POST /api/manual/cancel    {"order": "<label>"}  a pending entry, with its bracket
    POST /api/manual/flatten   the manual trade at market, every order of it cancelled
    POST /api/bot/auto         {"on": false}  the bot's automatic trading off (the pause switch)
    POST /api/bot/take-over    {"reason": "stop too far", "note": "…"}  the open bot trade becomes
                               the owner's (PRD E9, Auto off only; `bot/takeover.py`)
    POST /api/bot/take-over/reason  {"change": "move", "order": "<label>", "reason": "news"}
                               the optional reason for a change just made to a taken-over trade

The same guard protects the writes of the owner's flow labels (#326, `flow_labels.py`).

**The monitor never holds the trading key.** A POST writes a command for the bot
(`bot/manual_channel.py`) and waits up to `WAIT` for the bot's answer: 200 done, 409 refused or
expired (the reason in the body), 502 the exchange refused it, 202 no answer yet (watch the
state). The bot not running (its state older than 5 s): 409 at once, nothing written.

**Security.** The monitor listens on 127.0.0.1. Every POST needs:

- the header `X-ADL-Token` with a token from `GET /api/manual/session` (kept in memory, one per
  page load, for `TOKEN_TTL`; a restart of the monitor issues new ones);
- an `Origin` equal to the monitor's own origin (`http://<Host>`), with a loopback `Host`
  (127.0.0.1, localhost, ::1): another web page, or a DNS-rebinding name, gets 403 and nothing
  is sent. The session endpoint checks the `Host` too, and no CORS header is ever sent, so
  another origin cannot read a token.
"""

import asyncio
import secrets
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.manual_channel import (
    STATE_STALE,
    Channel,
    CommandKind,
    ManualCommand,
    new_id,
)
from agentic_daytrade_lab.monitor.schema import (
    BotAutoData,
    BotAutoRequest,
    BotOrdersData,
    BotOrdersMessage,
    BotSwitch,
    BotTakeOverRequest,
    ManualBookData,
    ManualCancelRequest,
    ManualMoveRequest,
    ManualOrderRequest,
    ManualResult,
    ManualSession,
    ManualStateData,
    ManualStateMessage,
    TakeoverReasonRequest,
)

Clock = Callable[[], datetime]
TOKEN_HEADER = "X-ADL-Token"
WAIT = 2.0
"""Seconds a POST waits for the bot's answer before it answers 202 (pending)."""
POLL = 0.02
TOKEN_TTL = timedelta(hours=24)
MAX_TOKENS = 64
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
NOT_RUNNING = "the bot is not running: its manual state is older than 5 s"
BY = "monitor"
STATUS_CODES = {"done": 200, "refused": 409, "expired": 409, "error": 502, "pending": 202}


class ManualPage:
    """The manual desk as the monitor serves it: the tokens, the bot's state, the commands."""

    def __init__(
        self, channel: Channel, asset: str, wait: float = WAIT, control: Control | None = None
    ) -> None:
        self.channel = channel
        self.asset = asset
        self.control = control
        """The bot's control switch, read only: the auto switch shown while the bot is down."""
        self.wait = wait
        self.tokens: dict[str, datetime] = {}
        self._sent: tuple[str, bool] | None = None
        self._bot_sent: str | None = None

    # --- the session ---------------------------------------------------------------------------

    def issue(self, now: datetime) -> str:
        self.tokens = {t: at for t, at in self.tokens.items() if now - at < TOKEN_TTL}
        while len(self.tokens) >= MAX_TOKENS:
            self.tokens.pop(min(self.tokens, key=self.tokens.__getitem__))
        token = secrets.token_urlsafe(32)
        self.tokens[token] = now
        return token

    def valid(self, token: str | None, now: datetime) -> bool:
        if not token:
            return False
        for known, at in self.tokens.items():
            if secrets.compare_digest(known, token) and now - at < TOKEN_TTL:
                return True
        return False

    # --- the state -----------------------------------------------------------------------------

    def state(self, now: datetime) -> ManualStateData:
        """The bot's state, `stale` and disabled when it is older than 5 s (or missing)."""
        return self._state(self.channel.state(), now)

    def _state(self, found: ManualStateData | None, now: datetime) -> ManualStateData:
        if found is None:
            return not_running(self.asset, now, self._switch())
        if now - found.as_of > STATE_STALE:
            auto = found.auto
            switch = self._switch()
            if switch != auto.switch:
                auto = BotAutoData(on=switch == "trading", switch=switch, since=None, by=None)
            return found.model_copy(
                update={
                    "stale": True,
                    "enabled": False,
                    "disabled_reason": NOT_RUNNING,
                    "auto": auto,
                }
            )
        return found

    def _switch(self) -> BotSwitch:
        if self.control is None:
            return "pause"
        return self.control.read() or "trading"

    def message(self, now: datetime, force: bool = False) -> ManualStateMessage | None:
        """The `manual_state` message when the state changed since the last one (or `force`)."""
        found = self.channel.state()
        return self._manual_message(found, self._state(found, now), now, force)

    def messages(
        self, now: datetime, force: bool = False
    ) -> list[ManualStateMessage | BotOrdersMessage]:
        """`manual_state` and `bot_orders`, each when it changed (or `force`), from ONE read of
        the bot's state file: the bot's own orders ride in it, so they cost no read."""
        found = self.channel.state()
        state = self._state(found, now)
        out: list[ManualStateMessage | BotOrdersMessage] = []
        desk = self._manual_message(found, state, now, force)
        if desk is not None:
            out.append(desk)
        bot = self._bot_message(found, state, now, force)
        if bot is not None:
            out.append(bot)
        return out

    def _manual_message(
        self, found: ManualStateData | None, state: ManualStateData, now: datetime, force: bool
    ) -> ManualStateMessage | None:
        key = ("" if found is None else found.model_dump_json(), state.stale)
        if not force and key == self._sent:
            return None
        if not force:
            self._sent = key
        return ManualStateMessage(asset=self.asset, ts=now, data=state)

    def _bot_message(
        self, found: ManualStateData | None, state: ManualStateData, now: datetime, force: bool
    ) -> BotOrdersMessage | None:
        """The bot's orders when they changed: the orders themselves, not the state's clock (the
        state is rewritten every second; its orders mostly are not)."""
        data = bot_orders_of(found, state.stale)
        key = "" if data is None else data.model_dump_json()
        if not force and key == self._bot_sent:
            return None
        if not force:
            self._bot_sent = key
        return BotOrdersMessage(asset=self.asset, ts=now, data=data)

    # --- the commands --------------------------------------------------------------------------

    async def send(self, kind: CommandKind, now: datetime, **fields: Any) -> JSONResponse:
        command = ManualCommand(id=new_id(), kind=kind, at=now, by=BY, **fields)
        if self.state(now).stale:
            return _answer(
                ManualResult(
                    id=command.id,
                    kind=kind,
                    status="refused",
                    ok=False,
                    reason=NOT_RUNNING,
                    label=None,
                    at=now,
                )
            )
        self.channel.prune(now)
        self.channel.send(command)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.wait
        while True:
            result = self.channel.result(command.id)
            if result is not None:
                return _answer(result)
            if loop.time() >= deadline:
                break
            await asyncio.sleep(POLL)
        return _answer(
            ManualResult(
                id=command.id,
                kind=kind,
                status="pending",
                ok=False,
                reason="the bot has not answered yet: watch the state",
                label=None,
                at=now,
            )
        )


def bot_orders_of(found: ManualStateData | None, stale: bool) -> BotOrdersData | None:
    """The bot's orders in its state, marked `stale` with it; None from a bot that never wrote a
    state (or one from before the bot's orders were carried)."""
    if found is None or found.bot_orders is None:
        return None
    if found.bot_orders.stale == stale:
        return found.bot_orders
    return found.bot_orders.model_copy(update={"stale": stale})


def not_running(asset: str, now: datetime, switch: BotSwitch = "pause") -> ManualStateData:
    """The state when the bot never wrote one: every control disabled."""
    return ManualStateData(
        asset=asset,
        as_of=now,
        run=None,
        stale=True,
        enabled=False,
        disabled_reason=NOT_RUNNING,
        bot_trade_open=False,
        last_price=None,
        slice_usd=None,
        max_slices=5,
        trade=None,
        orders=[],
        book=ManualBookData(
            day_pnl_btc=None,
            week_pnl_btc=None,
            daily_drawdown_btc=None,
            weekly_drawdown_btc=None,
            blocked=False,
            reason=None,
        ),
        auto=BotAutoData(on=switch == "trading", switch=switch, since=None, by=None),
    )


def _answer(result: ManualResult) -> JSONResponse:
    return JSONResponse(result.model_dump(mode="json"), status_code=STATUS_CODES[result.status])


def loopback_host(host: str | None) -> bool:
    """The `Host` header names this machine's loopback (not a DNS name pointed at it)."""
    if not host:
        return False
    name = urlsplit(f"//{host}").hostname
    return name in LOOPBACK


def same_origin(origin: str | None, host: str | None) -> bool:
    """`Origin` is the monitor's own: `http://<Host>` (or https), on a loopback host."""
    if not origin or not loopback_host(host):
        return False
    return origin in (f"http://{host}", f"https://{host}")


GUARDED = (
    "/api/manual/",
    "/api/bot/",
    "/api/flow-labels",
    "/api/settings/trading-mode",
    "/api/cases",
    "/api/settings/ranges",  # #382: the prefix also covers /preview
)
"""Every non-GET request under these paths passes the guard first (before its body is read);
#326's flow labels (`flow_labels.py`) write through the same guard, and so do the test-mode
switch (`mode_settings.py`, it decides whether bot trades count) and the cases journal
(`cases.py`) since #370: a page in the owner's browser cannot post to them cross-origin."""


def refusal(request: Request, page: ManualPage, now: datetime) -> str | None:
    """Why a request to a guarded path is refused (403), or None."""
    if not same_origin(request.headers.get("origin"), request.headers.get("host")):
        return "refused: not the monitor's own page (Origin)"
    if not page.valid(request.headers.get(TOKEN_HEADER), now):
        return "refused: no valid session token"
    return None


def manual_routes(app: FastAPI, page: ManualPage, clock: Clock) -> None:
    """The routes of the module's docstring, and the guard in front of their POSTs: a
    middleware, so a refused request is answered 403 before its body is even validated."""

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method != "GET" and request.url.path.startswith(GUARDED):
            why = refusal(request, page, clock())
            if why is not None:
                return JSONResponse({"detail": why}, status_code=403)
        return await call_next(request)

    @app.get("/api/manual/session")
    def session(request: Request) -> ManualSession:
        if not loopback_host(request.headers.get("host")):
            raise HTTPException(status_code=403, detail="refused: the monitor is local only")
        return ManualSession(token=page.issue(clock()))

    @app.get("/api/manual/state")
    def state() -> ManualStateData:
        return page.state(clock())

    @app.post("/api/manual/order", response_model=ManualResult)
    async def order(body: Annotated[ManualOrderRequest, Body()]) -> JSONResponse:
        return await page.send(
            "order", clock(), side=body.side, price=body.price, market=body.market
        )

    @app.post("/api/manual/move", response_model=ManualResult)
    async def move(body: Annotated[ManualMoveRequest, Body()]) -> JSONResponse:
        return await page.send("move", clock(), order=body.order, price=body.price)

    @app.post("/api/manual/cancel", response_model=ManualResult)
    async def cancel(body: Annotated[ManualCancelRequest, Body()]) -> JSONResponse:
        return await page.send("cancel", clock(), order=body.order)

    @app.post("/api/manual/flatten", response_model=ManualResult)
    async def flatten() -> JSONResponse:
        return await page.send("flatten", clock())

    @app.post("/api/bot/auto", response_model=ManualResult)
    async def auto(body: Annotated[BotAutoRequest, Body()]) -> JSONResponse:
        return await page.send("auto", clock(), on=body.on)

    @app.post("/api/bot/take-over", response_model=ManualResult)
    async def take_over(body: Annotated[BotTakeOverRequest, Body()]) -> JSONResponse:
        return await page.send("takeover", clock(), reason=body.reason, note=body.note)

    @app.post("/api/bot/take-over/reason", response_model=ManualResult)
    async def take_over_reason(body: Annotated[TakeoverReasonRequest, Body()]) -> JSONResponse:
        return await page.send(
            "reason",
            clock(),
            change=body.change,
            order=body.order,
            reason=body.reason,
            note=body.note,
        )
