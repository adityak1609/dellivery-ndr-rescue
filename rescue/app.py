"""Web and eval contracts. The request owns the synchronous action until it is durable."""

import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .demo import DemoGateway
from .service import Conflict, Missing, Rescue
from .store import Store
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


def create_app(settings=None, *, transport=None, now=time.time, sleep=time.sleep):
    cfg = settings or Settings.from_env()
    store = Store(cfg)
    gateway = Gateway(store, cfg, transport=transport, now=now, sleep=sleep)
    demo = DemoGateway(store, cfg, now=now, sleep=sleep) if cfg.demo_enabled else None
    flow = Rescue(store, cfg, gateway, demo)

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
                    except SQLAlchemyError:
                        logging.getLogger(__name__).error("Reminder scan failed")

        worker = asyncio.create_task(reminders())
        try:
            yield
        finally:
            finished.set()
            await worker
            gateway.client.close()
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

    if cfg.demo_enabled:

        @api.get("/")
        def home():
            return FileResponse(STATIC / "index.html")

        @api.post("/api/demo/conversations")
        def start_demo(payload: DemoStart):
            return flow.start_demo(payload.lose_reply)

        @api.post("/api/demo/conversations/{cid}/messages")
        def demo_turn(cid: str, payload: Turn):
            return flow.turn(cid, payload.text, demo=True)

        @api.get("/api/demo/conversations/{cid}/timeline")
        def demo_timeline(cid: str):
            return flow.timeline(cid, demo=True)

        api.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    return api
