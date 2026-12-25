"""Check two explicitly requested slots on a new disposable sandbox shipment only."""

import os
from datetime import datetime, timedelta
from uuid import uuid4

import httpx

from rescue.tms import IST


def probe():
    base = os.environ["TMS_BASE_URL"].rstrip("/")
    if not base.startswith("https://"):
        raise ValueError("Expected HTTPS")
    with httpx.Client(base_url=base, trust_env=False, timeout=15, follow_redirects=False) as c:
        tenant = c.post(
            "/v1/sandbox/tenants", json={"name": "Synthetic revision " + uuid4().hex[:8]}
        )
        c.headers["Authorization"] = "Bearer " + tenant.json()["api_key"]
        fixture = c.post(
            "/v1/sandbox/ndr",
            json={
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "language": "en",
                "customer_name": "Synthetic",
            },
        )
        path = "/v1/shipments/" + fixture.json()["awb"]
        day = datetime.now(IST).date() + timedelta(days=1)
        if day.weekday() == 6:
            day += timedelta(days=1)
        for slot in ["afternoon", "evening"]:
            body = {"date": day.isoformat(), "slot": slot, "note": "Synthetic confirmed change"}
            res = c.post(path + "/reattempt", json=body, headers={"Idempotency-Key": str(uuid4())})
            current = c.get(path).json()
            print(
                "Request",
                slot,
                "HTTP",
                res.status_code,
                "current",
                current.get("status"),
                "slot",
                (current.get("next_attempt") or {}).get("slot"),
            )
            if current.get("next_attempt") != {"date": body["date"], "slot": slot}:
                if slot == "afternoon":
                    raise RuntimeError()
                break


if __name__ == "__main__":
    try:
        probe()
    except (ValueError, KeyError, RuntimeError, httpx.HTTPError):
        raise SystemExit("Could not verify revision") from None
