from dataclasses import replace

import pytest
from pydantic import ValidationError

from rescue.config import policies


def test_policy_tone_language_and_action(tms):
    policy = policies('{"Test Brand":{"tone":"warm","languages":["hi"],"actions":["reattempt"]}}')
    flow = tms.app.state.service
    flow.cfg = replace(tms.settings, brands=policy)
    tms.reason = "COD_NOT_READY"
    opener = tms.start()["messages"][0]["text"]
    assert "Namaste" in opener and "STOP" in opener and "link" not in opener.lower()
    tms.turn("UPI link bhej do")
    tms.turn("haan")
    assert not tms.writes and tms.timeline()["owner"] == "ops"
    assert tms.turn("STOP") == [] and tms.effects[-1].endswith("/opt-out")


def test_policy_defaults_and_validation(tms):
    with pytest.raises(ValidationError):
        policies('{"Brand":{"actions":["refund"]}}')
    with pytest.raises(ValidationError):
        policies('{"Brand":{"languages":[]}}')
    with pytest.raises(ValueError):
        policies('{"Brand":{}, "brand":{}}')
    tms.start()
    tms.turn("tomorrow morning")
    assert "kaalai" in tms.turn("Tamil")[0]["text"]
    assert "subah" in tms.turn("Hindi")[0]["text"]
    assert not tms.writes
    flow = tms.app.state.service
    flow.cfg = replace(tms.settings, brands=policies('{"Test Brand":{"actions":[]}}'))
    tms.turn("yes")
    assert tms.timeline()["owner"] == "ops" and not tms.writes


def test_recover_without_customer_retry(tms):
    cid = tms.start()["conversation_id"]
    tms.turn("tomorrow morning")
    tms.failures = ["crash"]
    with pytest.raises(RuntimeError, match="restart"):
        tms.turn("yes")
    flow = tms.app.state.service
    flow.recover(cid)
    flow.recover(cid)
    assert len(tms.effects) == len(tms.writes) == 1
    assert tms.timeline()["phase"] == "scheduled"
    assert tms.requests[-1][0] == "GET"
    assert tms.client.get("/api/chat/" + cid).json()["chat"][-1]["author"] == "agent"


def test_credential_not_forwarded_to_changed_origin(tms):
    tms.start()
    tms.turn("tomorrow evening")
    tms.app.state.service.gateway.origin = "https://changed.invalid"
    tms.turn("yes")
    assert tms.timeline()["phase"] == "ops"
    assert not tms.writes and len(tms.requests) == 2
