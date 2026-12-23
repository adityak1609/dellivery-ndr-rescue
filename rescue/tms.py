"""Synchronous transport and reconciliation for the two authorised write types."""

import logging
import random
import time
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx

from .language import valid_day
from .store import record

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


def evidence(kind, data, awb, payload):
    if not isinstance(data, dict) or data.get("awb") != awb:
        return "unknown"
    if kind == "opt-out":
        if data.get("opted_out") is True:
            return "applied"
        return "absent" if data.get("opted_out") is False else "unknown"
    nxt = data.get("next_attempt")
    if data.get("status") == "REATTEMPT_SCHEDULED" and isinstance(nxt, dict):
        if all(nxt.get(k) == payload[k] for k in ("date", "slot")):
            return "applied"
        return "conflict"
    if data.get("opted_out") or data.get("status") == "RTO_CONFIRMED":
        return "conflict"
    if data.get("status") == "NDR" and "next_attempt" in data and nxt is None:
        return "absent"
    return "unknown"


class Gateway:
    def __init__(self, store, settings, transport=None, now=time.time, sleep=time.sleep):
        self.store, self.now, self.sleep = store, now, sleep
        self.client = httpx.Client(
            base_url=settings.tms_url or "https://unused.invalid",
            transport=transport,
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            trust_env=False,
        )

    def today(self):
        return datetime.fromtimestamp(self.now(), IST).date()

    def backoff(self, attempt):
        self.sleep((2**attempt) * random.uniform(0.25, 0.45))

    def reserve(self, tenant):
        while (wait := self.store.budget(tenant, self.now())) > 0:
            if wait > 90:
                raise TransportFailure(429)
            self.sleep(wait + 0.025)

    def request(self, tenant, key, path, *, action=None, params=None):
        if action is None:
            self.reserve(tenant)
        headers = {"Authorization": "Bearer " + key}
        try:
            if action is not None:
                headers["Idempotency-Key"] = action.id
                r = self.client.post(path, json=action.payload, headers=headers)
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

    def read(self, tenant, key, path, params=None):
        for attempt in range(4):
            status, data = self.request(tenant, key, path, params=params)
            if status == 200 and data:
                return data
            if status not in (0, 200, 408, 429) and status < 500:
                break
            if attempt < 3 and status != 429:
                self.backoff(attempt)
        raise TransportFailure(status)

    def lookup(self, tenant, key, awb):
        page = self.read(tenant, key, "/v1/ndr", {"awb": awb})
        rows = page.get("data")
        if not isinstance(rows, list):
            raise TransportFailure(502)
        ndr = next((r for r in rows if isinstance(r, dict) and r.get("awb") == awb), None)
        if ndr is None:
            raise TransportFailure(404)
        state = self.read(tenant, key, "/v1/shipments/" + awb)
        if state.get("awb") != awb or not isinstance(state.get("opted_out"), bool):
            raise TransportFailure(502)
        return ndr, state

    def reconcile(self, session, case, action, awb, key):
        try:
            data = self.read(case.tenant, key, "/v1/shipments/" + awb)
            outcome = evidence(action.kind, data, awb, action.payload)
        except TransportFailure:
            outcome = "unknown"
        record(session, case, "shipment_checked", outcome=outcome)
        session.commit()
        return outcome

    def send(self, session, case, action):
        """Caller owns the shipment lock. A committed 'sending' row can survive a crash."""
        awb, key = self.store.credentials(case)
        path = f"/v1/shipments/{awb}/{action.kind}"
        if action.state == "sending":
            # Recovery after a worker exited during IO. Never blindly resend.
            previous = self.reconcile(session, case, action, awb, key)
            if previous != "absent":
                return previous
        while action.sends < 3:
            # The wait may cross midnight in India. Check the day after waiting,
            # and mark the dispatch only when the request can actually leave.
            try:
                self.reserve(case.tenant)
            except TransportFailure:
                record(session, case, "rate_limited")
                return "unknown"
            if action.kind == "reattempt" and (
                case.suppressed
                or not valid_day(date.fromisoformat(action.payload["date"]), self.today())
            ):
                return "invalid"
            action.state = "sending"
            action.sends += 1
            record(session, case, "write_started", action=action.kind, attempt=action.sends)
            session.commit()
            status, body = self.request(case.tenant, key, path, action=action)
            if 200 <= status < 300:
                if (
                    action.sends == 1
                    and evidence(action.kind, body, awb, action.payload) == "applied"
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
