import pytest


@pytest.mark.parametrize("reply", ["STOP", "tomorrow", "human", "idiot", ""])
def test_silence_and_cancel(tms, reply):
    cid = tms.start()["conversation_id"]
    flow = tms.app.state.service
    tms.now += flow.cfg.reminder_seconds - 1
    flow.sweep(cid)
    assert not any(x["kind"] == "reminder_sent" for x in tms.timeline()["events"])
    if reply:
        tms.turn(reply)
    tms.now += 1
    flow.sweep(cid)
    flow.sweep(cid)
    if not reply:
        assert tms.timeline()["owner"] == "agent"
    tms.now += flow.cfg.handoff_seconds
    flow.sweep(cid)
    flow.sweep(cid)
    kinds = [ev["kind"] for ev in tms.timeline()["events"]]
    assert kinds.count("reminder_sent") == kinds.count("silence_handoff") == int(not reply)
    if not reply:
        assert tms.timeline()["owner"] == "ops"
