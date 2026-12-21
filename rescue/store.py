"""Only structured data crosses this boundary. Never persist raw customer turns."""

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


class Event(Base):
    __tablename__ = "events"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment: Mapped[str] = mapped_column(ForeignKey("shipments.id"), index=True)
    at: Mapped[float] = mapped_column(Float, default=time.time)
    kind: Mapped[str]
    detail: Mapped[dict] = mapped_column(JSON)


def record(session, case, kind, **detail):
    session.add(Event(shipment=case.id, kind=kind, detail=detail))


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
        return self.box.encrypt(json.dumps([awb, key]).encode())

    def credentials(self, case):
        return json.loads(self.box.decrypt(case.sealed))

    @contextmanager
    def locked(self, ref):
        lock_id = int.from_bytes(bytes.fromhex(ref[:16]), signed=True)
        with self.stripes[lock_id % len(self.stripes)]:
            if self.pg:
                with self.locks.connect() as conn:
                    conn.execute(text("select pg_advisory_lock(:n)"), {"n": lock_id})
                    conn.commit()
                    # NullPool closes the physical session, releasing the lock
                    # on normal exit, exceptions, or process death.
                    yield
            else:
                # The SQLite local profile runs one process with threaded handlers.
                yield

    def budget(self, tenant, now, pause=0):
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
            wait = max(b.until, b.calls[0] + 60 if len(b.calls) >= 30 else 0) - now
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
