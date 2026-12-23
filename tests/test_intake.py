from dataclasses import replace

import pytest
from sqlalchemy import select

from rescue.store import Action, Case
from rescue.tms import TransportFailure


def fixture(tms):
    # TestClient without a lifespan context allows deterministic worker ticks.
    tms.settings = replace(tms.settings, feed_key="feed-only", webhook_token="synthetic-hook")
    tms.client = tms.connect()
    feed = tms.app.state.intake
    for suffix in ("0001", "0002", "0003"):
        awb = "FEED" + suffix
        tms.states["Bearer feed-only", awb] = {
            "awb": awb,
            "status": "NDR",
            "opted_out": suffix == "0003",
            "next_attempt": None,
        }
    return feed


def row(suffix):
    return {
        "awb": "FEED" + suffix,
        "ndr_id": "ndr-FEED" + suffix,
        "brand": "Test Brand",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "attempt_no": 1,
        "status": "open",
    }


def test_webhook_then_poll_restart_and_missing_hook(tms):
    feed = fixture(tms)
    tms.pages = {
        1: {"page": 1, "next_page": 3, "data": [row("0001"), row("0002")]},
        3: {"page": 3, "next_page": None, "data": [row("0002"), row("0003")]},
    }
    msg = {"event": "ndr.created", "data": {**row("0001"), "brand": "Untrusted Name"}}
    path = "/api/webhooks/ndr"
    assert tms.client.post(path, json=msg).status_code == 403
    for _ in range(2):
        assert (
            tms.client.post(
                path, json=msg, headers={"Authorization": "Bearer synthetic-hook"}
            ).status_code
            == 202
        )
    assert not tms.requests
    feed.tick()
    assert [r[1] for r in tms.requests] == [
        "/v1/ndr",
        "/v1/shipments/FEED0001",
        "/v1/ndr",
        "/v1/shipments/FEED0002",
    ]
    tms.sleep(11)
    tms.client = tms.connect()
    feed = tms.app.state.intake
    feed.tick()
    assert tms.requests[-1][1] == "/v1/shipments/FEED0003"
    tms.sleep(61)
    feed.tick()
    assert tms.requests[-1][1] == "/v1/ndr"
    with feed.store.session() as db:
        cases = list(db.scalars(select(Case).where(Case.tenant == feed.tenant)))
        assert len(cases) == 3
        for case in cases:
            assert case.brand == "Test Brand"
            events = feed.flow.timeline(case.id)["events"]
            assert sum(e["kind"] == "opener_sent" for e in events) == int(not case.suppressed)
    assert len(tms.effects) == 0
    assert all(req[2] == "Bearer feed-only" for req in tms.requests)


def test_nonadvancing_page_and_priority(tms):
    feed = fixture(tms)
    tms.pages = {1: {"page": 1, "data": [], "next_page": 1}}
    with pytest.raises(TransportFailure):
        feed.poll()
    for _ in range(19):
        feed.gateway.reserve(feed.tenant, background=True)
    with pytest.raises(TransportFailure):
        feed.gateway.reserve(feed.tenant, background=True)
    # Ten interactive requests still fit the same rolling minute.
    for _ in range(10):
        feed.gateway.reserve(feed.tenant)
    assert tms.now == tms.initial
    feed.gateway.reserve(feed.tenant)
    assert tms.now >= tms.initial + 60


def test_poll_yields_to_pending_dispatch(tms):
    feed = fixture(tms)
    case = tms.start(awb="FEED0001", key="feed-only")["conversation_id"]
    with feed.store.session.begin() as db:
        db.add(Action(shipment=case, id=case, revision=1, kind="reattempt", payload={}))
    with pytest.raises(TransportFailure):
        feed.gateway.reserve(feed.tenant, background=True)
    assert feed.gateway.reserve(feed.tenant) is None


def test_bulk_status_is_optional_but_eligibility_is_checked(tms):
    feed = fixture(tms)
    batch = [row("0001"), row("0002"), row("0003")]
    for item in batch:
        del item["status"]
    batch[1]["status"] = "closed"
    tms.pages = {1: {"page": 1, "next_page": None, "data": batch}}
    feed.tick()
    assert len(tms.requests) == 3
    with feed.store.session() as db:
        cases = list(db.scalars(select(Case).where(Case.tenant == feed.tenant)))
        assert {(case.suffix, case.phase) for case in cases} == {
            ("0001", "collect"),
            ("0003", "suppressed"),
        }


def test_live_web_chat_reads_operator_replies(tms):
    cid = tms.start()["conversation_id"]
    url = "/api/chat/" + cid
    assert tms.client.get(url).json()["chat"][0]["author"] == "agent"
    assert tms.client.post(url, json={"text": "tomorrow morning"}).status_code == 200
    auth = {"Authorization": "Bearer synthetic-ops", "X-Desk-Session": "a" * 48}
    desk = "/api/desk/" + cid
    assert tms.client.post(desk + "/takeover", headers=auth).status_code == 200
    assert (
        tms.client.post(
            desk + "/messages", headers=auth, json={"template": "desk_slot"}
        ).status_code
        == 200
    )
    last = tms.client.get(url).json()["chat"][-1]
    assert last["author"] == "desk"
    assert tms.client.get(url, params={"after": last["id"]}).json()["chat"] == []
    assert tms.client.post(url, json={"text": "STOP"}).json() == {"messages": []}
    assert tms.client.get(url).json()["suppressed"]
