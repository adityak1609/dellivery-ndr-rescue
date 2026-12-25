from dataclasses import replace

import pytest

AUTH = {"Authorization": "Bearer synthetic-ops", "X-Desk-Session": "a" * 48}


def claim(tms):
    path = "/api/desk/" + tms.start()["conversation_id"]
    assert tms.client.post(path + "/takeover", headers=AUTH).is_success
    return path


def test_typed_reply_takeover_and_handback(tms):
    path = claim(tms)
    for promise in ["I'll arrange a refund", "Free delivery today", "Extra discount", "रिफंड मिलेगा"]:
        assert (
            tms.client.post(path + "/messages", json={"text": promise}, headers=AUTH).status_code
            == 422
        )
    assert tms.client.post(
        path + "/messages", json={"text": "Checking availability."}, headers=AUTH
    ).is_success
    assert tms.client.get(path, headers=AUTH).json()["chat"][-1]["text"] == "Checking availability."
    assert tms.turn("yes") == []
    assert tms.client.post(path + "/handback", headers=AUTH).is_success
    tms.turn("tomorrow afternoon")
    tms.turn("yes")
    assert len(tms.effects) == 1 and "Checking availability." not in str(tms.timeline())
    assert all(
        "operator" in ev["detail"]
        for ev in tms.timeline()["events"]
        if ev["kind"] in ("taken_over", "desk_reply", "handed_back")
    )


@pytest.mark.parametrize("kind", ["reattempt", "rto"])
def test_operator_needs_customer_yes(tms, kind):
    path = claim(tms)
    proposal = {"kind": kind}
    if kind == "reattempt":
        proposal.update(date="2026-12-22", slot="morning")
    assert (
        tms.client.post(
            path + "/propose", json=proposal, headers={**AUTH, "X-Desk-Session": "b" * 48}
        ).status_code
        == 409
    )
    assert tms.client.post(path + "/propose", json=proposal, headers=AUTH).is_success
    assert not tms.writes and tms.timeline()["phase"] == "confirm"
    tms.failures = ["lost"]
    tms.turn("yes")
    tms.turn("yes")
    assert len(tms.effects) == 1 and tms.effects[0].endswith("/" + kind)


def test_stop_blocks_desk(tms):
    path = claim(tms)
    tms.turn("STOP")
    for action, payload in [
        ("propose", {"kind": "rto"}),
        ("handback", {}),
        ("messages", {"text": "Hello"}),
    ]:
        assert tms.client.post(path + "/" + action, json=payload, headers=AUTH).status_code == 409
    assert len(tms.writes) == 1


def test_path_webhook_only_enqueues_hint(tms, caplog):
    token = "a" * 48
    tms.settings = replace(tms.settings, feed_key="feed", webhook_token=token)
    tms.client = tms.connect()
    payload = {
        "event": "ndr.created",
        "data": {"awb": "FEED0001", "ndr_id": "fixture", "brand": "spoof"},
    }
    base = "/api/webhooks/ndr/"
    assert tms.client.post(base + "b" * 48, json=payload).status_code == 404
    assert tms.client.post(base + token, json=payload).status_code == 202
    assert not tms.requests and token not in caplog.text
