"""Structured diagnostics only. Private application data is sealed at rest."""

import hashlib
import hmac
import json
import secrets
import threading
import time
from contextlib import contextmanager

from cryptography.fernet import Fernet
from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool

from .config import Settings


class Base(DeclarativeBase):
    pass


class Case(Base):
    __tablename__ = "shipments"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    reference: Mapped[str] = mapped_column(String(64), unique=True)
    tenant: Mapped[str] = mapped_column(String(64), index=True)
    sealed: Mapped[bytes] = mapped_column(LargeBinary)
    brand: Mapped[str]
    suffix: Mapped[str]
    reason: Mapped[str]
    attempt: Mapped[int]
    language: Mapped[str]
    phase: Mapped[str] = mapped_column(default="collect")
    day: Mapped[str | None]
    slot: Mapped[str | None]
    revision: Mapped[int] = mapped_column(default=0)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    lose_reply: Mapped[bool] = mapped_column(Boolean, default=False)


class Action(Base):
    __tablename__ = "actions"
    __table_args__ = (UniqueConstraint("shipment", "kind", "revision"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    shipment: Mapped[str] = mapped_column(ForeignKey("shipments.id"))
    kind: Mapped[str]
    revision: Mapped[int]
    payload: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(default="ready")
    sends: Mapped[int] = mapped_column(default=0)


def prior_booking(session, shipment):
    action = session.scalar(
        select(Action)
        .where(Action.shipment == shipment, Action.kind == "reattempt", Action.state == "applied")
        .order_by(Action.revision.desc())
        .limit(1)
    )
    return {k: action.payload[k] for k in ("date", "slot")} if action else None


class Context(Base):
    """Separate table so existing pilot shipments remain readable after upgrade."""

    __tablename__ = "case_context"
    shipment: Mapped[str] = mapped_column(ForeignKey("shipments.id"), primary_key=True)
    address: Mapped[bytes | None]
    proposed: Mapped[str] = mapped_column(default="reattempt")
    attempted: Mapped[float | None] = mapped_column(Float)
    opened: Mapped[float | None] = mapped_column(Float)
    resolved: Mapped[float | None] = mapped_column(Float)
    reminded: Mapped[float | None] = mapped_column(Float)
    operator: Mapped[str | None]
    workspace: Mapped[str | None] = mapped_column(index=True)


class Chat(Base):
    """Access-controlled conversational content, separate from audit events."""

    __tablename__ = "chat"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment: Mapped[str] = mapped_column(ForeignKey("shipments.id"), index=True)
    at: Mapped[float] = mapped_column(Float)
    author: Mapped[str]
    sealed: Mapped[bytes]


class Outcome(Base):
    __tablename__ = "physical_outcomes"
    shipment: Mapped[str] = mapped_column(ForeignKey("shipments.id"), primary_key=True)
    outcome: Mapped[str]
    cost_paise: Mapped[int | None]


class Event(Base):
    __tablename__ = "events"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment: Mapped[str] = mapped_column(ForeignKey("shipments.id"), index=True)
    at: Mapped[float] = mapped_column(Float, default=time.time)
    kind: Mapped[str]
    detail: Mapped[dict] = mapped_column(JSON)


def record(session, case, kind, **detail):
    session.add(Event(shipment=case.id, kind=kind, detail=detail))


class ModelAllowance(Base):
    __tablename__ = "model_allowance"
    pilot: Mapped[str] = mapped_column(String(32), primary_key=True)
    attempts: Mapped[int]


class Budget(Base):
    __tablename__ = "api_budgets"
    tenant: Mapped[str] = mapped_column(String(64), primary_key=True)
    calls: Mapped[list] = mapped_column(JSON)
    until: Mapped[float] = mapped_column(Float, default=0)


class Store:
    def __init__(self, settings: Settings):
        self.engine = create_engine(settings.db_url, hide_parameters=True, pool_pre_ping=True)
        self.pg = self.engine.dialect.name == "postgresql"
        if self.pg:
            # Advisory locks survive transaction commits in the service. Use a
            # dedicated connection so lock waiters cannot exhaust the data pool.
            self.locks = create_engine(settings.db_url, poolclass=NullPool, hide_parameters=True)
        else:

            @event.listens_for(self.engine, "connect")
            def setup(conn, _):
                conn.execute("PRAGMA busy_timeout=15000")
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA journal_mode=WAL")

        self.session = sessionmaker(self.engine, expire_on_commit=False)
        self.stripes = [threading.RLock() for _ in range(257)]
        self.budget_lock = threading.Lock()
        self.secret = settings.secret
        self.box = Fernet(settings.secret)
        Base.metadata.create_all(self.engine)

    def fingerprint(self, *parts):
        return hmac.new(self.secret, json.dumps(parts).encode(), hashlib.sha256).hexdigest()

    def seal(self, awb, key):
        return self.encrypt([awb, key])

    def encrypt(self, data):
        return self.box.encrypt(json.dumps(data).encode())

    def decrypt(self, data):
        return json.loads(self.box.decrypt(data))

    def body(self, action):
        if action.kind == "address":
            return self.decrypt(action.payload["sealed"].encode())["body"]
        return action.payload

    def credentials(self, case):
        return self.decrypt(case.sealed)

    @contextmanager
    def locked(self, ref):
        lock_id = int.from_bytes(bytes.fromhex(ref[:16]), signed=True)
        with self.stripes[lock_id % len(self.stripes)]:
            if self.pg:
                with self.locks.begin() as conn:
                    # The lock transaction has its own connection, separate from
                    # action commits. It also works with transaction-mode pooling.
                    conn.execute(text("select pg_advisory_xact_lock(:n)"), {"n": lock_id})
                    yield
            else:
                # The SQLite local profile runs one process with threaded handlers.
                yield

    def budget(self, tenant, now, pause=0, *, background=False):
        """Reserve a request start or return seconds to wait. Shared across replicas."""
        with self.budget_lock, self.session.begin() as session:
            if self.pg:
                session.execute(
                    text("select pg_advisory_xact_lock(:n)"), {"n": int(tenant[:15], 16)}
                )
            b = session.get(Budget, tenant)
            if b is None:
                b = Budget(tenant=tenant, calls=[], until=0)
                session.add(b)
            b.calls = [ts for ts in b.calls if ts > now - 60]
            if pause:
                b.until = max(b.until, now + pause)
                return 0
            if background:
                # Never queue feed reads ahead of a durable customer action.
                active = session.scalar(
                    select(Action.id)
                    .join(Case, Case.id == Action.shipment)
                    .where(Case.tenant == tenant, Action.state.in_(("ready", "sending")))
                    .limit(1)
                )
                if active:
                    return 1
            limit = 20 if background else 30
            wait = max(b.until, b.calls[0] + 60 if len(b.calls) >= limit else 0) - now
            if wait <= 0:
                b.calls = b.calls + [now]
                return 0
            return wait

    def find_ref(self, cid, demo):
        with self.session() as s:
            return s.scalar(select(Case.reference).where(Case.id == cid, Case.demo == demo))

    def close(self):
        self.engine.dispose()
        if self.pg:
            self.locks.dispose()


def new_id():
    return secrets.token_urlsafe(24)
