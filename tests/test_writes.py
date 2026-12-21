from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest


def propose(t):
    t.start()
    assert "2026-12-22" in t.turn("tomorrow evening")[0]["text"]
    assert not t.writes


@pytest.mark.parametrize(
    "failure,methods",
    [
        ([], ["POST"]),
        (["lost"], ["POST", "GET"]),
        (["incomplete"], ["POST", "GET"]),
        (["500", "stale"], ["POST", "GET", "POST", "GET"]),
        (["429"], ["POST", "POST", "GET"]),
        (["500", "429", "lost"], ["POST", "GET", "POST", "POST", "GET"]),
    ],
)
def test_effect_once(tms, failure, methods):
    propose(tms)
    tms.failures = list(failure)
    tms.requests.clear()
    assert "booked" in tms.turn("yes")[0]["text"]
    tms.turn("yes")
    assert [r[0] for r in tms.requests] == methods
    assert len(tms.effects) == 1
    assert len({k for k, b in tms.writes}) == 1
    assert all(b == tms.writes[0][1] for k, b in tms.writes)
    if "429" in failure:
        assert tms.now - tms.initial >= 16
    if "500" in failure:
        assert tms.now > tms.initial
    events = [e["kind"] for e in tms.timeline()["events"]]
    assert events.index("consent") < events.index("intent_saved") < events.index("write_started")
    assert events.count("scheduled") == 1
    assert "duplicate_prevented" in events
    assert ("shipment_checked" in events) == bool(failure)


@pytest.mark.parametrize(
    "faults",
    [["conflict"], ["lost", "get500", "get500", "get500", "get500"], ["500", "500", "500"]],
)
def test_unknown_or_conflict_never_claims_success(tms, faults):
    propose(tms)
    tms.failures = list(faults)
    assert "booked" not in tms.turn("yes")[0]["text"]
    assert tms.timeline()["owner"] == "ops"
    assert len(tms.writes) == (3 if faults[0] == "500" else 1)
    assert tms.turn("yes") == []


def test_rejection_requires_new_consent(tms):
    propose(tms)
    tms.failures = ["422"]
    assert "booked" not in tms.turn("yes")[0]["text"]
    tms.turn("yes")
    assert len(tms.writes) == 1 and not tms.effects
    tms.turn("tomorrow morning")
    tms.turn("yes")
    assert len(tms.effects) == 1 and tms.writes[0][0] != tms.writes[1][0]


def test_two_starts_concurrent_yes_and_synchronous_http(tms):
    with ThreadPoolExecutor(2) as pool:
        ids = list(pool.map(lambda _: tms.start()["conversation_id"], range(2)))
        assert ids[0] == ids[1]
        tms.turn("tomorrow afternoon")
        entered, release = Event(), Event()

        def block():
            entered.set()
            assert release.wait(timeout=10)

        tms.before_post = block
        a = pool.submit(tms.turn, "yes")
        assert entered.wait(timeout=5)
        b = pool.submit(tms.turn, "yes")
        assert not a.done() and not b.done()
        release.set()
        for f in (a, b):
            assert "booked" in f.result(timeout=10)[0]["text"]
    assert len(tms.effects) == len(tms.writes) == 1
    assert tms.timeline()["phase"] == "scheduled"


def test_restart_recovers_without_resending(tms):
    propose(tms)
    tms.failures = ["crash"]
    with pytest.raises(RuntimeError, match="simulated process restart"):
        tms.turn("yes")
    with tms.connect() as tms.client:
        assert "booked" in tms.turn("yes")[0]["text"]
        assert len(tms.writes) == len(tms.effects) == 1
        assert tms.requests[-1][0] == "GET"


def test_same_awb_different_keys(tms):
    propose(tms)
    first = tms.url
    tms.start(key="other-synthetic-tenant")
    assert first != tms.url
    tms.turn("tomorrow morning")
    tms.turn("yes")
    tms.turn("yes", first)
    assert len(tms.effects) == 2
    assert tms.requests[-1][2] == "Bearer synthetic-tenant"
    assert tms.requests[-2][2] == "Bearer other-synthetic-tenant"
    assert tms.timeline()["slot"] == "morning"


def test_per_key_capacity(tms):
    store = tms.app.state.service.store
    for i in range(30):
        assert store.budget("a" * 64, 100) == 0
    assert store.budget("a" * 64, 120) == 40
    assert store.budget("b" * 64, 120) == 0
    assert store.budget("a" * 64, 160.001) == 0
