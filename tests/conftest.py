import json
import os
from datetime import datetime

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from rescue.app import create_app
from rescue.config import Settings
from rescue.store import Action
from rescue.tms import IST

HOOK = "/api/eval/conversations"


class FakeTMS:
    def __init__(self):
        self.now = datetime(2026, 12, 21, 11, 0, tzinfo=IST).timestamp()
        self.initial = self.now
        self.states = {}
        self.bodies = {}
        self.effects = []
        self.requests = []
        self.writes = []
        self.failures = []
        self.language = "en"
        self.attempt = 2
        self.reason = "CUSTOMER_NOT_REACHABLE"
        self.remark = ""
        self.before_post = None
        self.already_suppressed = False
        self.pin_allowed = True
        self.city = "Test City"
        self.pages = {}

    def clock(self):
        return self.now

    def sleep(self, amount):
        self.now += amount

    def __call__(self, req):
        token = req.headers["Authorization"]
        assert token.startswith("Bearer ")
        assert req.url.host == "test.invalid"
        path = req.url.path
        self.requests.append((req.method, path, token, self.now))
        if path.startswith("/v1/pincodes/"):
            return httpx.Response(
                200,
                json={
                    "pincode": path.split("/")[-1],
                    "serviceable": self.pin_allowed,
                    "valid": True,
                },
            )
        if path == "/v1/ndr":
            if "page" in req.url.params:
                page = int(req.url.params["page"])
                assert req.url.params["per_page"] == "50" and req.url.params["status"] == "open"
                return httpx.Response(200, json=self.pages[page])
            awb = req.url.params["awb"]
            self.states.setdefault(
                (token, awb),
                {
                    "awb": awb,
                    "status": "NDR",
                    "next_attempt": None,
                    "opted_out": self.already_suppressed,
                    "payment_mode": "COD",
                    "address": {"line1": "Private Test Address", "city": self.city},
                },
            )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "brand": "Test Brand",
                            "awb": awb,
                            "ndr_id": "ndr-" + awb,
                            "status": "open",
                            "reason_code": self.reason,
                            "attempt_no": self.attempt,
                            "courier_remark": self.remark,
                            "customer": {
                                "name": "Private Test Name",
                                "phone": "5555555555",
                                "preferred_language": self.language,
                            },
                            "address": {"line1": "Private Test Address"},
                        }
                    ]
                },
            )
        awb = path.split("/")[3]
        state = self.states[(token, awb)]
        if req.method == "GET":
            if self.failures and self.failures[0] == "get500":
                self.failures.pop(0)
                return httpx.Response(500, json={})
            return httpx.Response(200, json=state)
        key = req.headers["Idempotency-Key"]
        payload = json.loads(req.content)
        # The persisted key and unchanged payload must be visible BEFORE every send.
        with self.app.state.service.store.session() as s:
            saved = s.get(Action, key)
            assert saved and saved.state == "sending"
            if saved.kind == "address":
                assert list(saved.payload) == ["sealed"]
                equal = self.app.state.service.store.body(saved) == payload
                assert equal
            else:
                assert saved.payload == payload
        self.writes.append((key, payload))
        if self.before_post:
            self.before_post()
        failure = self.failures.pop(0) if self.failures else ""
        if failure == "429":
            return httpx.Response(429, headers={"Retry-After": "16"}, json={})
        if failure == "500":
            return httpx.Response(500, json={})
        if failure == "422":
            return httpx.Response(422, json={"error": {"code": "BAD_DATE"}})
        if failure == "conflict":
            state.update(
                status="REATTEMPT_SCHEDULED", next_attempt={"slot": "morning", "date": "2026-12-24"}
            )
            return httpx.Response(500, json={})
        if key not in self.bodies:
            self.effects.append(path)
            if path.endswith("/opt-out"):
                assert payload == {}
                state["opted_out"] = True
            elif path.endswith("/address"):
                assert (
                    self.pin_allowed
                    and self.requests[-2][1] == "/v1/pincodes/" + payload["pincode"]
                )
                state["address"] = payload
            elif path.endswith("/payment-mode"):
                assert payload == {"mode": "prepaid"}
                state.update(payment_mode="PREPAID_PENDING", payment_link="private-test-link")
            elif path.endswith("/rto"):
                assert payload.get("reason")
                state["status"] = "RTO_CONFIRMED"
            else:
                assert path.endswith("/reattempt")
                state.update(
                    status="REATTEMPT_SCHEDULED",
                    next_attempt={k: payload[k] for k in ("date", "slot")},
                )
            self.bodies[key] = payload
        assert self.bodies[key] == payload
        if failure == "lost":
            raise httpx.ReadTimeout("response dropped", request=req)
        if failure == "crash":
            raise RuntimeError("simulated process restart")
        if failure == "incomplete":
            return httpx.Response(200, json={"awb": awb})
        if failure == "stale":
            return httpx.Response(200, json={"awb": awb, "status": "NDR", "next_attempt": None})
        return httpx.Response(200, json=state)

    def connect(self):
        self.app = create_app(
            self.settings, transport=httpx.MockTransport(self), now=self.clock, sleep=self.sleep
        )
        return TestClient(self.app)

    def start(self, awb="SYNTHETIC0001", key="synthetic-tenant"):
        response = self.client.post(HOOK, json={"awb": awb, "tms_api_key": key})
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"conversation_id", "messages"}
        self.url = HOOK + "/" + body["conversation_id"]
        return body

    def turn(self, text, url=None):
        response = self.client.post((url or self.url) + "/messages", json={"text": text})
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"messages"} and all(set(m) == {"text"} for m in body["messages"])
        return body["messages"]

    def timeline(self):
        return self.client.get(self.url + "/timeline").json()


@pytest.fixture
def tms(tmp_path):
    t = FakeTMS()
    t.settings = Settings(
        "https://test.invalid",
        os.getenv("TEST_DATABASE_URL") or "sqlite:///" + (tmp_path / "test.sqlite").as_posix(),
        Fernet.generate_key(),
        True,
        True,
        ops_token="synthetic-ops",
    )
    with t.connect() as t.client:
        yield t


@pytest.fixture
def return_vote(tms):
    """Independent offline decline vote for return flow tests. No gold labels or TMS access."""
    import re

    from rescue.intent import Intent

    class Classifier:
        client = httpx.Client(trust_env=False)

        def extract(self, data):
            text = data["message"].casefold()
            reject = bool(
                re.search(
                    r"\bcancel\b|\breturn\b|\brefus\w*|send it back|don't want|not ordered|never ordered|didn't order|nahi chahiye|wapas|नहीं चाहिए|रद्द|वापस|வேண்டாம்|ரத்து|திருப்பி",
                    text,
                )
            )
            return (
                Intent(
                    intent="decline_order" if reject else "unclear",
                    date=None,
                    slot=None,
                    consent="none",
                    abusive=False,
                    language="unknown",
                    script="mixed",
                ),
                0,
                0,
            )

    if tms.app.state.service.extractor is None:
        tms.app.state.service.extractor = Classifier()
