import pytest


def book(tms):
    tms.start()
    tms.turn("tomorrow evening")
    tms.turn("yes")


@pytest.mark.parametrize("failure", ["lost", "500", "conflict", "422"])
def test_change_preserves_prior_state_and_keys(tms, failure):
    book(tms)
    tms.turn("actually make it morning")
    assert tms.timeline()["phase"] == "confirm" and len(tms.effects) == 1
    tms.failures = [failure]
    tms.turn("yes")
    tms.turn("yes")
    assert len({k for k, _ in tms.writes}) == 2
    if failure in {"lost", "500"}:
        assert tms.timeline()["phase"] == "scheduled" and tms.timeline()["slot"] == "morning"
        assert len(tms.effects) == 2
        assert len(tms.writes) == (3 if failure == "500" else 2)
    else:
        assert tms.timeline()["owner"] == "ops" and len(tms.effects) == 1


def test_unclaimed_ops_resume_and_reopen(tms):
    tms.start()
    assert tms.turn("please transfer to a human")
    assert tms.turn("hmm") == []
    assert tms.start()["messages"]
    tms.turn("tomorrow evening")
    assert tms.timeline()["phase"] == "confirm"
    assert "evening" in tms.start()["messages"][0]["text"]
    tms.turn("yes")
    assert "booked" in tms.start()["messages"][0]["text"]


def test_no_duplicate_on_same_booking(tms):
    book(tms)
    tms.turn("tomorrow evening")
    tms.turn("yes")
    assert tms.timeline()["phase"] == "scheduled"
    assert len(tms.effects) == 1


def test_abort_change_keeps_original(tms):
    book(tms)
    tms.turn("tomorrow morning")
    tms.turn("no")
    assert tms.timeline()["phase"] == "scheduled"
    assert tms.timeline()["slot"] == "evening"
    assert len(tms.writes) == 1


def test_silence_handoff_holds_once(tms):
    cid = tms.start()["conversation_id"]
    flow = tms.app.state.service
    tms.now += flow.cfg.reminder_seconds
    flow.sweep(cid)
    tms.now += flow.cfg.handoff_seconds
    flow.sweep(cid)
    assert tms.turn("any update")
    assert not tms.turn("any update")
    tms.turn("tomorrow morning")
    assert tms.timeline()["phase"] == "confirm"
