"""Web and eval contracts. The request owns the synchronous action until it is durable."""

import asyncio
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from cryptography.fernet import InvalidToken
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .demo import DemoGateway
from .desk import Access, Desk
from .intake import Intake
from .service import Conflict, Missing, Rescue
from .store import Case, Store
from .tms import Gateway, TransportFailure

STATIC = Path(__file__).parent / "static"


class PrivateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Start(PrivateInput):
    awb: str = Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    tms_api_key: SecretStr = Field(min_length=1, max_length=1024)


class Turn(PrivateInput):
    text: str = Field(min_length=1, max_length=1500, repr=False)


class DemoStart(PrivateInput):
    lose_reply: bool = True
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
        "CUSTOMER_REFUSED",
    ] = "CUSTOMER_NOT_REACHABLE"
    language: Literal["en", "hi", "hinglish", "ta", "unknown"] = "en"


class DeskReply(PrivateInput):
    template: str | None = Field(default=None, min_length=1, max_length=32)
    text: str | None = Field(default=None, min_length=1, max_length=500, repr=False)


class DeskProposal(PrivateInput):
    kind: Literal["reattempt", "rto"]
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d\d-\d\d$")
    slot: Literal["morning", "afternoon", "evening"] | None = None


class FinalScan(PrivateInput):
    outcome: Literal["delivered", "rto"]
    cost_paise: int | None = Field(default=None, ge=0, le=100000000, strict=True)


def create_app(settings=None, *, transport=None, now=time.time, sleep=time.sleep):
    cfg = settings or Settings.from_env()
    store = Store(cfg)
    gateway = Gateway(store, cfg, transport=transport, now=now, sleep=sleep)
    demo = DemoGateway(store, cfg, now=now, sleep=sleep) if cfg.demo_enabled else None
    flow = Rescue(store, cfg, gateway, demo)
    desk = Desk(flow)
    intake = Intake(flow) if cfg.feed_key else None

    @asynccontextmanager
    async def lifecycle(app):
        finished = asyncio.Event()

        async def reminders():
            while not finished.is_set():
                try:
                    await asyncio.wait_for(finished.wait(), timeout=10)
                except TimeoutError:
                    try:
                        await asyncio.to_thread(flow.sweep)
                        await asyncio.to_thread(flow.recover)
                    except (SQLAlchemyError, InvalidToken):
                        logging.getLogger(__name__).error("Background conversation check failed")

        async def receive():
            while not finished.is_set():
                try:
                    await asyncio.to_thread(intake.tick)
                except (TransportFailure, SQLAlchemyError):
                    logging.getLogger(__name__).warning("Intake deferred")
                try:
                    await asyncio.wait_for(finished.wait(), timeout=5)
                except TimeoutError:
                    continue

        workers = [asyncio.create_task(reminders())]
        if intake:
            workers.append(asyncio.create_task(receive()))
        try:
            yield
        finally:
            finished.set()
            await asyncio.gather(*workers)
            gateway.client.close()
            if flow.extractor:
                flow.extractor.client.close()
            if demo:
                demo.client.close()
            store.close()

    api = FastAPI(
        title="Dellivery NDR Rescue",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifecycle,
    )
    api.state.service = flow
    api.state.intake = intake

    @api.middleware("http")
    async def protect(request: Request, call_next):
        size = request.headers.get("content-length", "0")
        if not size.isdecimal() or len(size) > 7 or int(size) > 16384:
            return JSONResponse({"error": "request_too_large"}, 413)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
            }
        )
        return response

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"error": "invalid_request"}, 422)

    @api.exception_handler(TransportFailure)
    async def transport_error(request, exc):
        code = exc.status if exc.status in {401, 403, 404, 429} else 503
        return JSONResponse({"error": "shipment_unavailable"}, code)

    @api.exception_handler(Missing)
    async def missing(request, exc):
        return JSONResponse({"error": "not_found"}, 404)

    @api.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"error": "case_not_pending"}, 409)

    @api.get("/healthz")
    def health():
        with store.engine.connect() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok"}

    if intake and cfg.webhook_token:

        @api.post("/api/webhooks/ndr", status_code=202)
        def webhook(payload: dict, authorization: str = Header(default="")):
            if not secrets.compare_digest(
                authorization.encode(), ("Bearer " + cfg.webhook_token).encode()
            ):
                raise HTTPException(403, "forbidden")
            return enqueue(payload)

        # The sandbox cannot attach bearer headers. A random path is a
        # capability. Neither receiver trusts data beyond the identifiers.
        if re.fullmatch(r"[a-zA-Z0-9_-]{43,128}", cfg.webhook_token):

            @api.post("/api/webhooks/ndr/{token}", status_code=202)
            def sandbox_hook(token: str, payload: dict):
                if not secrets.compare_digest(token.encode(), cfg.webhook_token.encode()):
                    raise Missing()
                return enqueue(payload)

        def enqueue(payload):
            if payload.get("event", payload.get("type")) != "ndr.created":
                raise HTTPException(422, "invalid_event")
            try:
                intake.enqueue(payload.get("data", payload.get("ndr", payload)), "webhook")
            except (ValueError, TypeError):
                raise HTTPException(422, "invalid_event") from None
            return {"accepted": True}

    if cfg.eval_enabled:

        @api.post("/api/eval/conversations")
        def open_case(payload: Start):
            key = payload.tms_api_key.get_secret_value()
            if not key.isascii() or not key.isprintable() or key.strip() != key or " " in key:
                raise HTTPException(422, "invalid_request")
            return flow.open(payload.awb, key)

        @api.post("/api/eval/conversations/{cid}/messages")
        def reply(cid: str, payload: Turn):
            # FastAPI runs synchronous handlers in its thread pool. No detached task.
            return flow.turn(cid, payload.text)

        @api.get("/api/eval/conversations/{cid}/timeline")
        def timeline(cid: str):
            return flow.timeline(cid)

    if cfg.ops_token:

        @api.post("/api/ops/conversations/{cid}/approve")
        def approve(cid: str, authorization: str = Header(default="")):
            if not secrets.compare_digest(
                authorization.encode(), ("Bearer " + cfg.ops_token).encode()
            ):
                raise HTTPException(403, "forbidden")
            return flow.turn(cid, "", desk=True)

        @api.get("/chat")
        def customer():
            return FileResponse(STATIC / "customer.html")

        @api.get("/api/chat/{cid}")
        def history(cid: str, after: int = 0):
            if not store.find_ref(cid, False):
                raise Missing()
            with store.session() as db:
                return {
                    "chat": desk.history(db, cid, after),
                    "suppressed": db.get(Case, cid).suppressed,
                }

        @api.post("/api/chat/{cid}")
        def message(cid: str, payload: Turn):
            return flow.turn(cid, payload.text)

    def demo_workspace(request):
        value = request.headers.get("x-demo-workspace")
        if value is None:
            return None
        if not cfg.demo_enabled or not re.fullmatch("[a-f0-9]{48}", value):
            raise HTTPException(403, "forbidden")
        return store.fingerprint("workspace", value)

    def access(request: Request):
        workspace = demo_workspace(request)
        operator = request.headers.get("x-desk-session", "")
        if not re.fullmatch("[a-f0-9]{48}", operator):
            raise HTTPException(403, "forbidden")
        if workspace is None and (
            not cfg.ops_token
            or not secrets.compare_digest(
                request.headers.get("authorization", "").encode(),
                ("Bearer " + cfg.ops_token).encode(),
            )
        ):
            raise HTTPException(403, "forbidden")
        return Access(workspace, store.fingerprint("desk", operator))

    DeskAccess = Annotated[Access, Depends(access)]
    if cfg.demo_enabled or cfg.ops_token:

        @api.get("/ops")
        def ops():
            return FileResponse(STATIC / "ops.html")

        @api.get("/api/desk")
        def queue(scope: DeskAccess):
            return desk.queue(scope)

        @api.get("/api/desk/{cid}")
        def conversation(cid: str, scope: DeskAccess):
            return desk.detail(cid, scope)

        @api.post("/api/desk/{cid}/takeover")
        def takeover(cid: str, scope: DeskAccess):
            return desk.change(cid, scope)

        @api.post("/api/desk/{cid}/release")
        def release(cid: str, scope: DeskAccess):
            return desk.change(cid, scope, release=True)

        @api.post("/api/desk/{cid}/messages")
        def desk_reply(cid: str, payload: DeskReply, scope: DeskAccess):
            if (payload.text is None) == (payload.template is None):
                raise HTTPException(422, "choose_one_reply")
            if payload.text is not None:
                cleaned = payload.text.strip()
                if not cleaned or re.search(
                    r"refund|discount|free[ -]*(?:delivery|shipping)|cashback|waiv|money back|रिफंड|छूट|मुफ्त|மீளளிப்பு|தள்ளுபடி|இலவச|பணம் திரும்ப|muft|paise wapas|booked|cancelled|canceled",
                    cleaned,
                    re.IGNORECASE,
                ):
                    raise HTTPException(422, "unsupported_claim")
            return desk.change(cid, scope, template=payload.template, text=payload.text)

        @api.post("/api/desk/{cid}/propose")
        def propose(cid: str, payload: DeskProposal, scope: DeskAccess):
            return desk.handback(cid, scope, payload)

        @api.post("/api/desk/{cid}/handback")
        def handback(cid: str, scope: DeskAccess):
            return desk.handback(cid, scope)

        @api.post("/api/desk/{cid}/outcome")
        def final_scan(cid: str, payload: FinalScan, scope: DeskAccess):
            return desk.outcome(cid, scope, payload.outcome, payload.cost_paise)

    if cfg.demo_enabled:

        @api.get("/")
        def home():
            return FileResponse(STATIC / "index.html")

        @api.post("/api/demo/conversations")
        def start_demo(payload: DemoStart, request: Request):
            return flow.start_demo(
                payload.lose_reply, demo_workspace(request), payload.reason, payload.language
            )

        @api.post("/api/demo/examples")
        def examples(scope: DeskAccess):
            return desk.examples(scope)

        @api.get("/api/demo/conversations/{cid}/chat")
        def customer_chat(cid: str, after: int = 0):
            if not store.find_ref(cid, True):
                raise Missing()
            with store.session() as db:
                return {"chat": desk.history(db, cid, after)}

        @api.post("/api/demo/conversations/{cid}/messages")
        def demo_turn(cid: str, payload: Turn):
            return flow.turn(cid, payload.text, demo=True)

        @api.get("/api/demo/conversations/{cid}/timeline")
        def demo_timeline(cid: str):
            return flow.timeline(cid, demo=True)

    if cfg.demo_enabled or cfg.ops_token:
        api.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    return api
