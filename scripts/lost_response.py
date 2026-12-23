"""Inject a lost successful reply at the transport boundary, only for a fresh sandbox fixture."""

import os
import tempfile
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from rescue.app import create_app
from rescue.config import Settings
from scripts.smoke import run


class DropOneSuccess(httpx.HTTPTransport):
    dropped = False
    writes_after_drop = 0

    def handle_request(self, request):
        booking = request.method == "POST" and request.url.path.endswith("/reattempt")
        if booking and self.dropped:
            self.writes_after_drop += 1
        result = super().handle_request(request)
        if booking and not self.dropped and 200 <= result.status_code < 300:
            self.dropped = True
            result.close()
            raise httpx.ReadTimeout("Synthetic response loss", request=request)
        return result


def check():
    with tempfile.TemporaryDirectory() as tmp:
        transport = DropOneSuccess(trust_env=False)
        cfg = Settings(
            os.environ["TMS_BASE_URL"].rstrip("/"),
            "sqlite:///" + (Path(tmp) / "probe.sqlite").as_posix(),
            Fernet.generate_key(),
            eval_enabled=True,
        )
        with TestClient(create_app(cfg, transport=transport)) as client:
            track = run(client)
        assert transport.dropped
        assert transport.writes_after_drop == 0
        assert any(
            e["kind"] == "shipment_checked" and e["detail"]["outcome"] == "applied"
            for e in track["events"]
        )
        print("PASS: successful TMS response discarded, state recovered, no further POST.")


if __name__ == "__main__":
    try:
        check()
    except (AssertionError, KeyError, IndexError, RuntimeError, ValueError, httpx.HTTPError) as exc:
        print("Probe failed:", type(exc).__name__)
        raise SystemExit(1) from None
