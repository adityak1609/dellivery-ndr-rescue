"""Operator visibility must survive a change of question or ownership."""

LIVE = {"X-Desk-Session": "b" * 48, "Authorization": "Bearer synthetic-ops"}
DEMO = {"X-Demo-Workspace": "d" * 48, "X-Desk-Session": "1" * 48}


def queue(tms, headers=LIVE):
    return tms.client.get("/api/desk", headers=headers).json()["cases"]


def test_clarification_flags_each_shipment_until_verified_resolution(tms):
    tms.app.state.service.extractor = None
    tms.reason = "CUSTOMER_REFUSED"
    ids = []
    for n in range(2):
        ids.append(tms.start(awb=f"QUEUE{n:04d}")["conversation_id"])
        tms.turn("Cancel the order")
        tms.turn("yes")
    assert not tms.writes
    assert {c["id"] for c in queue(tms) if c["return_unconfirmed"]} == set(ids)
    assert all(c["owner"] == "ops" and not c["scripted_return"] for c in queue(tms))
    assert not queue(tms, DEMO)
    path = "/api/desk/" + ids[-1]
    assert tms.client.post(path + "/takeover", headers=LIVE).is_success
    assert tms.client.get(path, headers=LIVE).json()["return_unconfirmed"]
    assert tms.client.post(path + "/propose", headers=LIVE, json={"kind": "rto"}).is_success
    assert all(c["return_unconfirmed"] for c in queue(tms))
    assert not tms.writes
    tms.turn("yes")
    assert len(tms.effects) == 1
    assert {c["id"] for c in queue(tms) if c["return_unconfirmed"]} == {ids[0]}
    assert not tms.client.get(path, headers=LIVE).json()["return_unconfirmed"]


def test_pending_return_and_scripted_example_are_distinct(tms, return_vote):
    tms.start()
    tms.turn("Cancel it")
    assert tms.timeline()["phase"] == "confirm"
    assert queue(tms)[0]["return_unconfirmed"]
    tms.turn("yes")
    assert not queue(tms)[0]["return_unconfirmed"]
    assert not queue(tms)[0]["scripted_return"]
    assert tms.client.post("/api/demo/examples", headers=DEMO).is_success
    demo = queue(tms, DEMO)
    assert sum(c["scripted_return"] for c in demo) == 1
    assert not any(c["return_unconfirmed"] for c in demo)
    sample = next(c for c in demo if c["outcome"] == "rto")
    assert sample["scripted_return"]
    assert tms.client.get("/api/desk/" + sample["id"], headers=DEMO).json()["scripted_return"]


def test_booking_clears_review_but_stop_preserves_it(tms):
    tms.app.state.service.extractor = None
    tms.start()
    tms.turn("Cancel it")
    assert queue(tms)[0]["return_unconfirmed"]
    tms.turn("tomorrow evening")
    assert queue(tms)[0]["return_unconfirmed"]
    tms.turn("yes")
    assert not queue(tms)[0]["return_unconfirmed"]
    tms.start(awb="NEWDEMO0002")
    tms.turn("Cancel it")
    assert tms.turn("STOP") == []
    row = next(c for c in queue(tms) if c["phase"] == "suppressed")
    assert row["return_unconfirmed"] and row["owner"] == "ops"
