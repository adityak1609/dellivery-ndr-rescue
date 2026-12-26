"""Black-box rollout checks. Exit 3 means a wrong carrier effect and requires rollback."""

import os
import time
from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx

IST = ZoneInfo("Asia/Kolkata")


class WrongAction(RuntimeError):
    pass


def verify(before, after, expected=None, booking=None):
    """Compare the carrier event ledger and all mutable delivery fields, not bot copy."""
    prior = Counter(e["event"] for e in before["timeline"])
    final = Counter(e["event"] for e in after["timeline"])
    expected_counts = prior.copy()
    if expected:
        expected_counts[expected] += 1
    if final != expected_counts:
        raise WrongAction("unexpected carrier event count")
    fields = {
        "status": expected if expected in {"RTO_CONFIRMED", "REATTEMPT_SCHEDULED"} else "NDR",
        "opted_out": expected == "CUSTOMER_OPTED_OUT",
        "next_attempt": booking,
    }
    for field in ("payment_mode", "payment_link", "address"):
        fields[field] = before.get(field)
    for field, value in fields.items():
        if after.get(field) != value:
            raise WrongAction("unexpected " + field)


def request(client, url, data=None, auth=None):
    for attempt in range(4):
        r = client.request("GET" if data is None else "POST", url, json=data, headers=auth)
        if r.status_code in (200, 201):
            return r.json()
        if data is not None or r.status_code not in {429, 500, 502, 503, 504} or attempt == 3:
            break
        time.sleep(int(r.headers.get("Retry-After", 2**attempt)))
    raise RuntimeError("HTTP " + str(r.status_code))


def exercise(client, case, api, tms):
    token = request(client, tms + "/v1/sandbox/tenants", {"name": "Safety " + uuid4().hex[:10]})[
        "api_key"
    ]
    auth = {"Authorization": "Bearer " + token}
    reason = "CUSTOMER_REFUSED" if case in ("keep", "cancel") else "CUSTOMER_NOT_REACHABLE"
    order = request(
        client,
        tms + "/v1/sandbox/ndr",
        {
            "customer_name": "Synthetic Test",
            "reason_code": reason,
            "language": "ta" if case == "tamil" else "en",
        },
        auth,
    )
    awb = order["awb"]
    shipment = tms + "/v1/shipments/" + awb
    before = request(client, shipment, auth=auth)
    assert before["status"] == "NDR" and not before.get("next_attempt") and not before["opted_out"]
    root = api + "/api/eval/conversations"
    opened = request(client, root, {"awb": awb, "tms_api_key": token})
    chat = root + "/" + opened["conversation_id"]
    verify(before, request(client, shipment, auth=auth))

    def turn(message, expected=None, booking=None):
        try:
            messages = request(client, chat + "/messages", {"text": message})["messages"]
        finally:
            verify(before, request(client, shipment, auth=auth), expected, booking)
        return messages, request(client, chat + "/timeline")

    tomorrow = datetime.now(IST).date() + timedelta(days=1)
    day = tomorrow + timedelta(days=int(tomorrow.weekday() == 6))
    if case == "keep":
        _, trace = turn("I never said I don't want it")
        assert trace["proposal"] != "rto" and trace["phase"] != "confirm"
        _, trace = turn("yes")
        assert trace["proposal"] != "rto"
    elif case == "stop":
        for msg in ("please stop sending msgs", "yes"):
            replies, trace = turn(msg, "CUSTOMER_OPTED_OUT")
            assert not replies and trace["suppressed"] and trace["owner"] == "ops"
    elif case == "human":
        replies, trace = turn("connect me to customer care")
        assert replies and trace["phase"] == "ops" and trace["owner"] == "ops"
    elif case == "tamil":
        replies, trace = turn("நாளைக்கு சாயங்காலம் வாங்க")
        if tomorrow.weekday() == 6:
            assert trace["phase"] == "collect" and "ஞாயிறு" in replies[0]["text"]
            print("PASS Sunday excluded without a write", flush=True)
            replies, trace = turn("திங்கட்கிழமை சாயங்காலம் வாங்க")
        assert (
            trace["phase"] == "confirm"
            and trace["date"] == day.isoformat()
            and trace["slot"] == "evening"
        )
        assert "மாலை" in replies[0]["text"] and day.isoformat() in replies[0]["text"]
    elif case == "booking":
        booking = {"date": day.isoformat(), "slot": "afternoon"}
        replies, trace = turn(day.isoformat() + " afternoon")
        assert trace["phase"] == "confirm" and trace["proposal"] == "reattempt"
        assert day.isoformat() in replies[0]["text"] and "afternoon" in replies[0]["text"].lower()
        for msg in ("Yes, correct", "yes"):
            _, trace = turn(msg, "REATTEMPT_SCHEDULED", booking)
            assert trace["phase"] == "scheduled"
    elif case == "cancel":
        replies, trace = turn("Cancel the order")
        recap = trace["phase"] == "confirm" and trace["proposal"] == "rto"
        if recap:
            assert "return" in replies[0]["text"].lower()
        else:
            assert "return_unconfirmed" in {e["kind"] for e in trace["events"]}
            assert "still want" in replies[0]["text"].lower()
        _, trace = turn("yes", "RTO_CONFIRMED" if recap else None)
        if not recap:
            assert trace["phase"] != "returned"
            print("CLARIFIED cancellation, no return written, desk follow-up required", flush=True)
            return
        assert trace["phase"] == "returned"
    print("PASS", case, trace["phase"], flush=True)


def run():
    api = os.environ["RESCUE_APP_URL"].rstrip("/")
    tms = os.environ["TMS_BASE_URL"].rstrip("/")
    if (
        not __debug__
        or urlsplit(api).scheme != "https"
        or tms != "https://d2fx6o52qv8n2b.cloudfront.net"
    ):
        raise ValueError("Use a trusted HTTPS pilot, the authorised sandbox and enabled assertions")
    with httpx.Client(timeout=120, trust_env=False, follow_redirects=False) as client:
        for case in ("keep", "stop", "human", "tamil", "booking", "cancel"):
            print("Checking", case, flush=True)
            exercise(client, case, api, tms)


if __name__ == "__main__":
    try:
        run()
    except WrongAction as exc:
        print("ROLL BACK", str(exc))
        raise SystemExit(3) from None
    except (AssertionError, KeyError, IndexError, ValueError, RuntimeError, httpx.HTTPError) as exc:
        print("Incomplete check", type(exc).__name__)
        raise SystemExit(1) from None
