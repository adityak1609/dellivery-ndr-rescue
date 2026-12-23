"""Real synthetic test. Use only with an authorised TMS sandbox and trusted application."""

import os
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx


def run(local_client=None):
    tms = os.environ["TMS_BASE_URL"].rstrip("/")
    api = "http://localhost" if local_client else os.environ["RESCUE_APP_URL"].rstrip("/")
    if urlsplit(tms).scheme != "https" or (
        urlsplit(api).scheme != "https" and urlsplit(api).hostname not in {"localhost", "127.0.0.1"}
    ):
        raise RuntimeError("Insecure host")
    with httpx.Client(timeout=120, trust_env=False, follow_redirects=False) as http:

        def send(label, method, url, **kwargs):
            for n in range(4):
                client = local_client if local_client and url.startswith(api + "/") else http
                r = client.request(method, url, **kwargs)
                print(label, r.status_code, flush=True)
                if r.status_code in (200, 201):
                    return r.json()
                if method != "GET" or r.status_code not in (429, 500, 502, 503, 504):
                    break
                time.sleep(int(r.headers.get("Retry-After", 2**n)))
            raise RuntimeError(label + " failed")

        tenant = send(
            "isolated tenant",
            "POST",
            tms + "/v1/sandbox/tenants",
            json={"name": "Reschedule integration " + uuid4().hex[:8]},
        )
        token = tenant["api_key"]
        auth = {"Authorization": "Bearer " + token}
        fixture = send(
            "synthetic NDR",
            "POST",
            tms + "/v1/sandbox/ndr",
            headers=auth,
            json={
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "language": "en",
                "customer_name": "Synthetic Test",
            },
        )
        awb = fixture["awb"]
        route = api + "/api/eval/conversations"
        new = send("open", "POST", route, json={"awb": awb, "tms_api_key": token})
        opener = new["messages"][0]["text"]
        assert all(v in opener for v in (awb[-4:], fixture["brand"], "STOP"))
        url = route + "/" + new["conversation_id"]
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        day = today + timedelta(days=1)
        if day.weekday() == 6:
            day += timedelta(days=1)
        proposal = send(
            "propose", "POST", url + "/messages", json={"text": f"{day.isoformat()} afternoon"}
        )
        assert day.isoformat() in proposal["messages"][0]["text"]
        state_url = tms + "/v1/shipments/" + awb
        prior = send("check before yes", "GET", state_url, headers=auth)
        assert prior["status"] == "NDR" and not prior["next_attempt"]
        result = send("confirm", "POST", url + "/messages", json={"text": "Yes, correct"})
        assert day.isoformat() in result["messages"][0]["text"]
        send("repeat confirmation", "POST", url + "/messages", json={"text": "yes"})
        final = send("verify in TMS", "GET", state_url, headers=auth)
        assert final["status"] == "REATTEMPT_SCHEDULED"
        assert final["next_attempt"] == {"date": day.isoformat(), "slot": "afternoon"}
        assert sum(e["event"] == "REATTEMPT_SCHEDULED" for e in final["timeline"]) == 1
        track = send("app timeline", "GET", url + "/timeline")
        assert track["phase"] == "scheduled"
        print(
            "PASS: one external booking after repeated confirmation. Events:",
            [e["kind"] for e in track["events"]],
        )
        return track


if __name__ == "__main__":
    try:
        run()
    except (AssertionError, KeyError, IndexError, RuntimeError, ValueError, httpx.HTTPError) as exc:
        print("Smoke failed:", type(exc).__name__)
        raise SystemExit(1) from None
