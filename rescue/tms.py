"""Synchronous transport and state-based reconciliation of authorised actions."""

import logging
import random
import time
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx

from .details import PIN, usable
from .language import SLOTS, options, valid_day
from .store import prior_booking, record

IST = ZoneInfo("Asia/Kolkata")
for name in ("httpx", "httpcore"):
    logging.getLogger(name).setLevel(logging.WARNING)


class TransportFailure(Exception):
    def __init__(self, status):
        self.status = status


def retry_delay(value, now):
    try:
        if value and value.strip().isdigit():
            return max(1, int(value))
        return max(1, parsedate_to_datetime(value).timestamp() - now)
    except (TypeError, ValueError, OverflowError, AttributeError):
        return 60


def evidence(kind, data, awb, payload, previous=None):
    if not isinstance(data, dict) or data.get("awb") != awb:
        return "unknown"
    if kind == "opt-out":
        if data.get("opted_out") is True:
            return "applied"
        return "absent" if data.get("opted_out") is False else "unknown"
    if data.get("opted_out") is True:
        return "conflict"
    if kind == "rto":
        if data.get("status") == "RTO_CONFIRMED":
            return "applied"
        return "absent" if data.get("status") == "NDR" else "conflict"
    if kind == "payment-mode":
        if data.get("payment_mode") == "PREPAID_PENDING":
            link = data.get("payment_link")
            return "applied" if isinstance(link, str) and link.strip() else "unknown"
        return (
            "absent"
            if data.get("status") == "NDR" and data.get("payment_mode") == "COD"
            else "unknown"
        )
    if kind == "address":
        address = usable(data.get("address"))
        if address and all(
            address.get(k) == payload[k] for k in ("line1", "landmark", "pincode", "city")
        ):
            return "applied"
        if address and address == previous and data.get("status") == "NDR":
            return "absent"
        return "conflict" if address else "unknown"
    nxt = data.get("next_attempt")
    if data.get("status") == "REATTEMPT_SCHEDULED" and isinstance(nxt, dict):
        if all(nxt.get(k) == payload[k] for k in ("date", "slot")):
            return "applied"
        if previous and nxt == previous:
            return "absent"
        return "conflict"
    if data.get("opted_out") or data.get("status") == "RTO_CONFIRMED":
        return "conflict"
    if data.get("status") == "NDR" and "next_attempt" in data and nxt is None:
        return "absent"
    return "unknown"


class Gateway:
    def __init__(self, store, settings, transport=None, now=time.time, sleep=time.sleep):
        self.store, self.now, self.sleep = store, now, sleep
        self.slot_ends = settings.slot_ends
        self.origin = settings.tms_url
        self.client = httpx.Client(
            base_url=settings.tms_url or "https://unused.invalid",
            transport=transport,
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            trust_env=False,
        )

    def today(self):
        return datetime.fromtimestamp(self.now(), IST).date()

    def can_book(self, day, slot):
        now = datetime.fromtimestamp(self.now(), IST)
        if not day or slot not in SLOTS:
            return False
        requested = date.fromisoformat(day)
        return valid_day(requested, now.date()) and (
            requested > now.date() or now.hour * 60 + now.minute < self.slot_ends[SLOTS.index(slot)]
        )

    def available_days(self, slot=None):
        # With no slot selected, a day is available until its last slot closes.
        return [d for d in options(self.today()) if self.can_book(d.isoformat(), slot or SLOTS[-1])]

    def backoff(self, attempt):
        self.sleep((2**attempt) * random.uniform(0.25, 0.45))

    def reserve(self, tenant, *, background=False):
        while (wait := self.store.budget(tenant, self.now(), background=background)) > 0:
            if background or wait > 90:
                raise TransportFailure(429)
            self.sleep(wait + 0.025)

    def request(self, tenant, key, path, *, action=None, params=None, background=False):
        if action is None:
            self.reserve(tenant, background=background)
        headers = {"Authorization": "Bearer " + key}
        try:
            if action is not None:
                headers["Idempotency-Key"] = action.id
                r = self.client.post(path, json=self.store.body(action), headers=headers)
            else:
                r = self.client.get(path, params=params, headers=headers)
        except httpx.TransportError:
            return 0, {}
        if r.status_code == 429:
            wait = retry_delay(r.headers.get("Retry-After"), self.now())
            self.store.budget(tenant, self.now(), pause=wait)
        try:
            body = r.json()
        except ValueError:
            body = {}
        return r.status_code, body if isinstance(body, dict) else {}

    def read(self, tenant, key, path, params=None, *, background=False):
        for attempt in range(4):
            status, data = self.request(tenant, key, path, params=params, background=background)
            if status == 200 and data:
                return data
            if status not in (0, 200, 408, 429) and status < 500:
                break
            if attempt < 3 and status != 429:
                self.backoff(attempt)
        raise TransportFailure(status)

    def page(self, tenant, key, number):
        if type(number) is not int or number < 1:
            raise ValueError("Expected a positive page number.")
        result = self.read(
            tenant,
            key,
            "/v1/ndr",
            {"page": number, "status": "open", "per_page": 50},
            background=True,
        )
        rows = result.get("data")
        following = result.get("next_page")
        if (
            result.get("page") != number
            or "next_page" not in result
            or not isinstance(rows, list)
            or len(rows) > 50
            or following is not None
            and (type(following) is not int or following <= number)
        ):
            raise TransportFailure(502)
        return rows, following

    def lookup(self, tenant, key, awb, *, background=False):
        page = self.read(tenant, key, "/v1/ndr", {"awb": awb}, background=background)
        rows = page.get("data")
        if not isinstance(rows, list):
            raise TransportFailure(502)
        ndr = next((r for r in rows if isinstance(r, dict) and r.get("awb") == awb), None)
        if ndr is None:
            raise TransportFailure(404)
        return ndr, self.shipment(tenant, key, awb, background=background)

    def shipment(self, tenant, key, awb, *, background=False):
        state = self.read(tenant, key, "/v1/shipments/" + awb, background=background)
        if state.get("awb") != awb or not isinstance(state.get("opted_out"), bool):
            raise TransportFailure(502)
        return state

    def reconcile(self, session, case, action, awb, key):
        try:
            data = self.read(case.tenant, key, "/v1/shipments/" + awb)
            previous = (
                self.store.decrypt(action.payload["sealed"].encode())["before"]
                if action.kind == "address"
                else None
            )
            if action.kind == "reattempt":
                previous = prior_booking(session, case.id)
            outcome = evidence(action.kind, data, awb, self.store.body(action), previous)
        except TransportFailure:
            outcome = "unknown"
        record(session, case, "shipment_checked", outcome=outcome)
        session.commit()
        return outcome

    def send(self, session, case, action):
        """Caller owns the shipment lock. A committed 'sending' row can survive a crash."""
        awb, key = self.store.credentials(case)
        # An environment change must never forward existing credentials to a new host.
        tenant = self.store.fingerprint("demo" if case.demo else self.origin, key)
        if tenant != case.tenant or self.store.fingerprint(tenant, awb) != case.reference:
            record(session, case, "credential_scope_mismatch")
            return "unknown"
        path = f"/v1/shipments/{awb}/{action.kind}"
        if action.state == "sending":
            # Recovery after a worker exited during IO. Never blindly resend.
            previous = self.reconcile(session, case, action, awb, key)
            if previous != "absent":
                return previous
        while action.sends < 3:
            # The wait may cross a slot cutoff or midnight. Recheck after waiting,
            # and mark the dispatch only when the request can actually leave.
            try:
                if action.kind == "address":
                    pin = self.store.body(action)["pincode"]
                    if not PIN.fullmatch(pin):
                        return "invalid"
                    check = self.read(case.tenant, key, "/v1/pincodes/" + pin)
                    if check.get("pincode") != pin or not all(
                        isinstance(check.get(k), bool) for k in ("valid", "serviceable")
                    ):
                        record(session, case, "lookup_unavailable")
                        return "unknown"
                    allowed = check["valid"] and check["serviceable"]
                    record(session, case, "pin_checked", serviceable=allowed)
                    if not allowed:
                        return "unsupported"
                self.reserve(case.tenant)
            except TransportFailure as exc:
                record(session, case, "rate_limited" if exc.status == 429 else "lookup_unavailable")
                return "unknown"
            if action.kind == "reattempt" and (
                case.suppressed or not self.can_book(action.payload["date"], action.payload["slot"])
            ):
                record(session, case, "slot_unavailable", revision=case.revision)
                return "invalid"
            action.state = "sending"
            action.sends += 1
            record(session, case, "write_started", action=action.kind, attempt=action.sends)
            session.commit()
            status, body = self.request(case.tenant, key, path, action=action)
            if 200 <= status < 300:
                if (
                    action.sends == 1
                    and evidence(action.kind, body, awb, self.store.body(action)) == "applied"
                ):
                    record(session, case, "response_verified", action=action.kind)
                    return "applied"
                record(
                    session, case, "verify_replay" if action.sends > 1 else "incomplete_response"
                )
            elif status == 429:
                record(session, case, "rate_limited")
                session.commit()
                continue
            elif status == 422:
                record(session, case, "rejected", status=422)
                return "invalid"
            elif status not in (0, 408, 409) and status < 500:
                record(session, case, "rejected", status=status)
                return "unknown"
            else:
                record(session, case, "response_unclear", status=status)
            session.commit()
            outcome = self.reconcile(session, case, action, awb, key)
            if outcome != "absent":
                return outcome
            if action.sends < 3:
                self.backoff(action.sends - 1)
        return "unknown"
