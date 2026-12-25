import json
from datetime import UTC, datetime

import httpx
import pytest

from rescue import bedrock


@pytest.fixture
def allowance(monkeypatch):
    monkeypatch.setattr(bedrock, "ATTEMPTS", 2)
    monkeypatch.setattr(bedrock, "END", datetime.max.replace(tzinfo=UTC))


def test_converse_limits_and_persistence(tms, allowance, caplog):
    flow = tms.app.state.service
    calls = []

    def server(r):
        calls.append(r)
        assert r.url.host == "bedrock-runtime.ap-south-1.amazonaws.com"
        assert r.headers["Authorization"] == "Bearer synthetic-key"
        assert json.loads(r.content)["inferenceConfig"]["maxTokens"] == 180
        assert b"tomorrow once I finish office" in r.content
        assert b"5555555555" not in r.content
        if len(calls) == 1:
            raise httpx.ReadTimeout("lost")
        result = {
            "intent": "reschedule",
            "consent": "none",
            "date": "2026-12-22",
            "slot": "evening",
            "abusive": False,
            "language": "en",
            "script": "latin",
        }
        return httpx.Response(
            200,
            json={
                "stopReason": "end_turn",
                "usage": {"inputTokens": 800, "outputTokens": 55},
                "output": {"message": {"content": [{"text": json.dumps(result)}]}},
            },
        )

    flow.extractor = bedrock.Bedrock(
        flow.store, "synthetic-key", transport=httpx.MockTransport(server)
    )
    tms.start()
    tms.turn("tomorrow once I finish office, 5555555555")
    assert len(calls) == 2 and tms.timeline()["phase"] == "confirm" and not tms.writes
    assert "synthetic-key" not in caplog.text + str(tms.timeline())
    flow.extractor.client.close()
    flow.extractor = bedrock.Bedrock(flow.store, "rotated", transport=httpx.MockTransport(server))
    assert not flow.extractor.reserve()
    tms.turn("yes")
    assert len(calls) == 2 and len(tms.writes) == 1


def test_denied_and_oversize_fail_closed(tms, allowance):
    flow = tms.app.state.service
    calls = []

    def deny(request):
        calls.append(1)
        return httpx.Response(403)

    flow.extractor = bedrock.Bedrock(flow.store, "synthetic", transport=httpx.MockTransport(deny))
    assert flow.extractor.extract({"message": "A" * 5000}) == (None, 0, 0)
    tms.start()
    tms.turn("Cancel it")
    assert calls == [1] and tms.timeline()["proposal"] != "rto"
    tms.turn("yes")
    assert not tms.writes
