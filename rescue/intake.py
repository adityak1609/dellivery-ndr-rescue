"""Durable webhook hints and resumable, lower-priority open-NDR scans."""

import re

from sqlalchemy import Float, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .store import Base
from .tms import TransportFailure


class Cursor(Base):
    __tablename__ = "feed_cursor"
    tenant: Mapped[str] = mapped_column(String(64), primary_key=True)
    page: Mapped[int]
    due: Mapped[float] = mapped_column(Float)


class Notice(Base):
    __tablename__ = "feed_inbox"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant: Mapped[str] = mapped_column(index=True)
    private: Mapped[bytes | None]
    source: Mapped[str]
    received: Mapped[float] = mapped_column(Float)
    due: Mapped[float] = mapped_column(Float)
    state: Mapped[str] = mapped_column(default="pending")
    failures: Mapped[int] = mapped_column(default=0)


def identity(row):
    if not isinstance(row, dict):
        raise TypeError("Expected an NDR")
    awb, ndr = row.get("awb"), row.get("ndr_id")
    if not (
        isinstance(awb, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{4,64}", awb)
        and isinstance(ndr, str)
        and 1 <= len(ndr) <= 128
    ):
        raise ValueError("Invalid NDR identifiers")
    return awb, ndr


def context(row, source):
    customer = row.get("customer")
    preference = customer.get("preferred_language") if isinstance(customer, dict) else None
    return {
        **{k: row.get(k) for k in ("reason_code", "attempt_no", "attempted_at", "brand")},
        "courier_remark": "not ordered"
        if "not ordered" in str(row.get("courier_remark", "")).casefold()
        else "",
        "customer": {
            **(
                {k: customer.get(k) for k in ("name", "phone")}
                if isinstance(customer, dict)
                else {}
            ),
            "preferred_language": preference
            if preference in ("en", "hi", "hinglish", "ta")
            else None,
        },
        "source": source,
    }


class Intake:
    def __init__(self, flow):
        self.flow = flow
        self.store = flow.store
        self.gateway = flow.gateway
        self.key = flow.cfg.feed_key
        self.tenant = self.store.fingerprint(flow.cfg.tms_url, self.key)

    def enqueue(self, row, source):
        awb, ndr = identity(row)
        digest = self.store.fingerprint("ndr", self.tenant, ndr)
        now = self.gateway.now()
        with self.store.locked(digest), self.store.session.begin() as db:
            if db.get(Notice, digest):
                return False
            private = self.store.encrypt(
                [awb, ndr, context(row, source) if source == "poll" else None]
            )
            db.add(
                Notice(
                    id=digest,
                    tenant=self.tenant,
                    source=source,
                    private=private,
                    received=now,
                    due=now,
                )
            )
        return True

    def poll(self):
        with self.store.session() as db:
            cursor = db.get(Cursor, self.tenant)
            if cursor and cursor.due > self.gateway.now():
                return
            page = cursor.page if cursor else 1
        rows, following = self.gateway.page(self.tenant, self.key, page)
        for row in rows:
            # Bulk pages omit status. They are filtered to open cases by the
            # query, and every new AWB still requires a live shipment check.
            if not isinstance(row, dict) or row.get("status", "open") != "open":
                continue
            try:
                self.enqueue(row, "poll")
            except ValueError:
                continue
        # Persist after enqueue. A crash midway repeats the page safely.
        with self.store.session.begin() as db:
            db.merge(
                Cursor(
                    tenant=self.tenant,
                    page=following or 1,
                    due=self.gateway.now() + (10 if following else 60),
                )
            )

    def consume(self):
        with self.store.session() as db:
            pending = list(
                db.scalars(
                    select(Notice)
                    .where(
                        Notice.tenant == self.tenant,
                        Notice.state == "pending",
                        Notice.due <= self.gateway.now(),
                    )
                    .order_by(Notice.source.desc(), Notice.received.desc())
                    .limit(20)
                )
            )
        for entry in pending:
            awb, ndr, row = self.store.decrypt(entry.private)
            try:
                if row is None:
                    # Webhook bodies are hints. Use only the trusted TMS for chat context.
                    data = self.gateway.read(
                        self.tenant, self.key, "/v1/ndr", {"awb": awb}, background=True
                    )
                    rows = data.get("data")
                    source = (
                        next(
                            (
                                item
                                for item in rows
                                if isinstance(item, dict)
                                and item.get("awb") == awb
                                and item.get("ndr_id") == ndr
                            ),
                            None,
                        )
                        if isinstance(rows, list)
                        else None
                    )
                    if not source:
                        raise TransportFailure(404)
                    row = context(source, "webhook")
                self.flow.open(awb, self.key, feed=row)
            except TransportFailure as exc:
                if exc.status == 429:
                    return
                with self.store.session.begin() as db:
                    notice = db.get(Notice, entry.id)
                    notice.failures += 1
                    notice.due = self.gateway.now() + min(300, 5 * 2 ** min(6, notice.failures))
                    if notice.failures >= 5:
                        notice.state = "review"
                continue
            with self.store.session.begin() as db:
                notice = db.get(Notice, entry.id)
                notice.state = "processed"
                notice.private = None

    def tick(self):
        # Canonical case locks and inbox uniqueness also protect repeated scans.
        self.consume()
        self.poll()
        self.consume()
