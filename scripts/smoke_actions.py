"""Exercise only new synthetic cases in a disposable sandbox namespace."""

import os
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def check():
    host = os.environ["TMS_BASE_URL"].rstrip("/")
    app = os.environ["RESCUE_APP_URL"].rstrip("/")
    if urlsplit(host).scheme != "https" or (
        urlsplit(app).scheme != "https" and urlsplit(app).hostname not in ("127.0.0.1", "localhost")
    ):
        raise RuntimeError("Insecure host")
    with httpx.Client(trust_env=False, timeout=120, follow_redirects=False) as http:

        def call(url, body=None, headers=None):
            for attempt in range(4):
                response = http.request(
                    "POST" if body is not None else "GET", url, json=body, headers=headers
                )
                if response.status_code in (200, 201):
                    return response.json()
                if body is not None or response.status_code not in (429, 500, 502, 503, 504):
                    break
                time.sleep(int(response.headers.get("Retry-After", 2**attempt)))
            raise RuntimeError("Request failed", response.status_code)

        for reason, turn, phase, event in [
            ("COD_NOT_READY", "Send me a payment link", "payment_pending", "PAYMENT_LINK_SENT"),
            ("CUSTOMER_REFUSED", "Cancel the order", "returned", "RTO_CONFIRMED"),
            ("CUSTOMER_NOT_REACHABLE", "STOP", "suppressed", "CUSTOMER_OPTED_OUT"),
            ("ADDRESS_ISSUE", "", "address_saved", "ADDRESS_UPDATED"),
        ]:
            print("Checking", phase, flush=True)
            token = call(
                host + "/v1/sandbox/tenants", {"name": "Synthetic verification " + uuid4().hex[:8]}
            )["api_key"]
            auth = {"Authorization": "Bearer " + token}
            fixture = call(
                host + "/v1/sandbox/ndr",
                {"reason_code": reason, "customer_name": "Synthetic Test", "language": "en"},
                auth,
            )
            awb = fixture["awb"]
            route = app + "/api/eval/conversations"
            created = call(route, {"awb": awb, "tms_api_key": token})
            url = route + "/" + created["conversation_id"]
            if reason == "ADDRESS_ISSUE":
                for pin in (
                    fixture["address"]["pincode"],
                    "560001",
                    "400001",
                    "600001",
                    "500001",
                    "700001",
                ):
                    if call(host + "/v1/pincodes/" + pin, headers=auth).get("serviceable") is True:
                        break
                else:
                    raise RuntimeError("No supported synthetic PIN")
                turn = "Flat 2, Demo Road, near Test Park, PIN " + pin
            msg = call(url + "/messages", {"text": turn})["messages"]
            if turn == "STOP":
                assert not msg
            else:
                assert "yes" in msg[0]["text"].lower()
                assert call(url + "/timeline")["phase"] == "confirm"
                call(url + "/messages", {"text": "yes"})
            call(url + "/messages", {"text": "yes"})
            track = call(url + "/timeline")
            live = call(host + "/v1/shipments/" + awb, headers=auth)
            events = [e["kind"] for e in track["events"]]
            print("Observed", track["phase"], events, flush=True)
            assert track["phase"] == phase
            assert sum(e["event"] == event for e in live["timeline"]) == 1
            if phase == "address_saved":
                assert (
                    live["address"]["pincode"] == pin and live["address"]["landmark"] == "Test Park"
                )
            if phase == "payment_pending":
                assert live["payment_mode"] == "PREPAID_PENDING" and live["payment_link"]
            if phase == "suppressed":
                assert live["opted_out"] is True
            if phase == "returned":
                assert live["status"] == "RTO_CONFIRMED"
            print("PASS", phase, flush=True)


if __name__ == "__main__":
    try:
        check()
    except (AssertionError, KeyError, IndexError, RuntimeError, ValueError, httpx.HTTPError) as exc:
        print(
            "Action smoke failed",
            type(exc).__name__,
            exc.args[1] if isinstance(exc, RuntimeError) and len(exc.args) > 1 else "",
        )
        raise SystemExit(1) from None
