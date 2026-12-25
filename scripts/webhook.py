"""Register the HTTPS capability and check that an isolated NDR arrived via webhook."""

import os
import re
import secrets
import time
from urllib.parse import urlsplit

import httpx


def verify():
    url = os.environ["RESCUE_APP_URL"].rstrip("/")
    host = os.environ["TMS_BASE_URL"].rstrip("/")
    token = os.environ["FEED_WEBHOOK_TOKEN"]
    if not re.fullmatch("[A-Za-z0-9_-]{43,128}", token):
        raise ValueError("Use secrets.token_urlsafe(36)")
    for endpoint in (url, host):
        u = urlsplit(endpoint)
        if u.scheme != "https" or not u.hostname or u.path or u.query or u.fragment or u.username:
            raise ValueError("Use an HTTPS origin")
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as client:
        carrier = {"Authorization": "Bearer " + os.environ["FEED_TMS_KEY"]}
        staff = {
            "Authorization": "Bearer " + os.environ["OPS_TOKEN"],
            "X-Desk-Session": secrets.token_hex(24),
        }
        queue = url + "/api/desk"
        before = {
            row["id"] for row in client.get(queue, headers=staff).raise_for_status().json()["cases"]
        }
        response = client.post(
            host + "/v1/webhooks", headers=carrier, json={"url": url + "/api/webhooks/ndr/" + token}
        )
        print("Register HTTP", response.status_code)
        response.raise_for_status()
        res = client.post(
            host + "/v1/sandbox/ndr",
            headers=carrier,
            json={
                "customer_name": "Synthetic",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "language": "en",
            },
        )
        print("Create synthetic NDR HTTP", res.status_code)
        awb = res.raise_for_status().json()["awb"]
        for _ in range(36):
            time.sleep(5)
            rows = client.get(queue, headers=staff).raise_for_status().json()["cases"]
            for row in rows:
                if row["id"] in before or row["awb_last4"] != awb[-4:]:
                    continue
                detail = (
                    client.get(queue + "/" + row["id"], headers=staff).raise_for_status().json()
                )
                if any(
                    e["kind"] == "ndr_received" and e["detail"].get("source") == "webhook"
                    for e in detail["timeline"]["events"]
                ):
                    print("PASS synthetic delivery via registered webhook")
                    return
        raise RuntimeError("No webhook receipt")


if __name__ == "__main__":
    try:
        verify()
    except (KeyError, RuntimeError, ValueError, httpx.HTTPError) as exc:
        print("Webhook verification incomplete", type(exc).__name__)
        raise SystemExit(1) from None
