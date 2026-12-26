"""Safety boundaries for the rules parser and the final TMS dispatch."""

from datetime import datetime

import pytest

from rescue.tms import IST


@pytest.mark.parametrize(
    "text",
    [
        "I don't want to cancel my order",
        "Cancel? No, I still want it",
        "I never refused delivery",
        "no problem, send my parcel",
        "No, I don't want a payment link",
        "मुझे पार्सल चाहिए, रद्द मत करो",
        "order cancel nahi karna",
        "ரத்து செய்ய வேண்டாம், பார்சல் வேண்டும்",
        "Can I return it later?",
        "I don't want this cancelled",
        "I don't want this returned",
        "Don't cancel, please bring it",
        "I don't want a return",
        "I want this delivered, not returned",
        "I never asked you to cancel it",
        "I don't want this order delayed",
        "Cancel my return, I need that parcel",
        "Why did you cancel it?",
    ],
)
def test_keep_or_uncertain_never_returns(tms, text):
    tms.reason = "CUSTOMER_REFUSED"
    tms.start()
    tms.turn(text)
    case = tms.timeline()
    tms.turn("yes")
    assert not tms.effects
    assert not tms.writes
    assert (case["phase"], case["proposal"]) != ("confirm", "rto")


@pytest.mark.parametrize(
    "change",
    [
        "actually I want it",
        "deliver it again please",
        "mujhe parcel chahiye",
        "मुझे ऑर्डर चाहिए",
        "எனக்கு பார்சல் வேண்டும்",
        "How long will this take?",
    ],
)
def test_changed_mind_revokes_return(tms, return_vote, change):
    tms.reason = "CUSTOMER_REFUSED"
    tms.start()
    tms.turn("Cancel it")
    assert tms.timeline()["phase"] == "confirm"
    tms.turn(change)
    tms.turn("yes")
    assert not tms.writes


def test_return_recap_explains_cancellation(tms, return_vote):
    tms.reason = "CUSTOMER_REFUSED"
    tms.start()
    recap = tms.turn("Please return this order")[0]["text"].lower()
    assert "cancel" in recap and "delivery" in recap and "return" in recap
    assert not tms.writes
    tms.turn("yes")
    assert len(tms.effects) == 1 and tms.effects[0].endswith("/rto")


@pytest.mark.parametrize(
    "text",
    [
        "please stop calling me, message instead",
        "Don't message me until tomorrow",
        "Don't stop my messages",
        "Stop the return, I still want this",
        "call mat karo, sirf message karo",
        "कॉल मत करो, मैसेज करो",
        "stop by tomorrow morning",
        "What happens if I type STOP?",
        "Don't message me, just call me",
        "Don't message me at night",
        "Stop messaging during work hours",
        "Don't send messages on weekends",
        "Why did you stop messaging me?",
        "Don't send messages in the afternoon",
    ],
)
def test_contact_or_delivery_preference_is_not_opt_out(tms, text):
    tms.start()
    tms.turn(text)
    assert not tms.writes and not tms.timeline()["suppressed"]


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        "please stop messaging me",
        "stop all messages",
        "don't contact me again",
        "messages band karo",
        "मैसेज बंद करो",
        "நிறுத்துங்கள்",
    ],
)
def test_explicit_opt_out_overrides_recap(tms, text):
    tms.start()
    tms.turn("tomorrow morning")
    assert tms.turn(text) == []
    assert tms.turn("yes") == []
    assert len(tms.effects) == 1 and tms.effects[0].endswith("/opt-out")


@pytest.mark.parametrize(
    "text",
    [
        "I won't be available tomorrow evening",
        "tomorrow morning doesn't work",
        "not on Tuesday morning",
        "kal subah nahi",
        "कल सुबह नहीं",
        "நாளை காலை வேண்டாம்",
        "last Monday afternoon",
        "next week Tuesday afternoon",
        "tomorrow morning or tomorrow afternoon",
        "not tomorrow, evening instead",
        "tomorrow evening, actually not tomorrow",
        "I can't make it then",
        "That doesn't work for me",
    ],
)
def test_negated_or_out_of_range_clears_stale_slot(tms, text):
    tms.start()
    tms.turn("tomorrow afternoon")
    tms.turn(text)
    tms.turn("yes")
    assert not tms.writes
    assert tms.timeline()["phase"] == "collect"


@pytest.mark.parametrize(
    "text",
    [
        "not Monday, Tuesday evening",
        "can't do today but tomorrow evening works",
        "tomorrow evening, not today",
        "tomorrow, not morning but evening",
        "Tuesday evening",
        "Tue evening",
        "mangalwar shaam",
        "मंगलवार शाम",
        "செவ்வாய்க்கிழமை மாலை",
    ],
)
def test_selected_day_and_slot(tms, text):
    tms.start()
    reply = tms.turn(text)
    assert not tms.writes
    assert tms.timeline()["phase"] == "confirm"
    assert "2026-12-22" in reply[-1]["text"]
    tms.turn("yes")
    assert len(tms.writes) == 1
    assert tms.writes[0][1]["date"] == "2026-12-22"
    assert tms.writes[0][1]["slot"] == "evening"


def test_tamil_evening_after_sunday_exclusion(tms):
    tms.now = datetime(2026, 12, 26, 18, 30, tzinfo=IST).timestamp()
    tms.language = "ta"
    tms.start()
    reply = tms.turn("நாளைக்கு சாயங்காலம் வாங்க")
    assert "ஞாயிறு" in reply[0]["text"] and not tms.writes
    recap = tms.turn("திங்கட்கிழமை சாயங்காலம் வாங்க")
    state = tms.timeline()
    assert (state["phase"], state["date"], state["slot"]) == ("confirm", "2026-12-28", "evening")
    assert "மாலை" in recap[0]["text"] and not tms.writes
    tms.turn("ஆம்")
    assert len(tms.effects) == 1 and tms.writes[0][1]["date"] == "2026-12-28"
    assert tms.writes[0][1]["slot"] == "evening"


def at(hour, minute=0, second=0):
    return datetime(2026, 12, 21, hour, minute, second, tzinfo=IST).timestamp()


@pytest.mark.parametrize("slot,hour", [("morning", 12), ("afternoon", 16), ("evening", 20)])
def test_exact_ist_cutoff(tms, slot, hour):
    tms.now = at(hour)
    tms.start()
    tms.turn("today " + slot)
    assert tms.timeline()["phase"] == "collect"
    tms.turn("yes")
    assert not tms.writes
    tms.turn("tomorrow " + slot)
    tms.turn("yes")
    assert len(tms.writes) == 1 and tms.writes[0][1]["date"] == "2026-12-22"


@pytest.mark.parametrize("wait", ["customer", "throttle", "approval"])
def test_expiry_between_recap_and_dispatch(tms, wait):
    from dataclasses import replace

    flow = tms.app.state.service
    if wait == "approval":
        flow.cfg = replace(tms.settings, approval_brands=frozenset({"test brand"}))
    tms.now = at(19, 59, 58)
    cid = tms.start()["conversation_id"]
    tms.turn("today evening")
    assert tms.timeline()["phase"] == "confirm"
    if wait == "customer":
        tms.now += 2
    if wait == "throttle":
        tms.failures = ["429"]
    tms.turn("yes")
    if wait == "approval":
        assert tms.timeline()["phase"] == "review"
        tms.now += 2
        flow.turn(cid, "", desk=True)
    assert len(tms.writes) == int(wait == "throttle")
    assert not tms.effects
    assert tms.timeline()["phase"] == "collect"


def test_past_slot_with_split_turns(tms):
    tms.now = at(21, 30)
    tms.start()
    tms.turn("morning")
    tms.turn("today")
    tms.turn("yes")
    assert not tms.writes


def test_only_offer_open_slots_today(tms):
    tms.now = at(16, 30)
    tms.start()
    reply = tms.turn("today")[0]["text"].lower()
    assert "evening" in reply and "morning" not in reply and "afternoon" not in reply
    tms.turn("evening")
    tms.now = at(20)
    reply = tms.turn("yes")[0]["text"]
    assert "2026-12-21" not in reply and "2026-12-22" in reply
    assert not tms.writes


@pytest.mark.parametrize("text", ["Send it back", "I don't want this order anymore"])
def test_explicit_decline_needs_separate_yes(tms, return_vote, text):
    tms.start()
    tms.turn(text)
    assert tms.timeline()["proposal"] == "rto" and not tms.writes
    tms.turn("yes")
    assert len(tms.effects) == 1 and tms.effects[0].endswith("/rto")


def test_configurable_slot_end_times(tms, monkeypatch):
    from rescue.config import Settings

    monkeypatch.setenv("SLOT_ENDS_IST", "11:30,15:45,19:15")
    monkeypatch.setenv("DATABASE_URL", tms.settings.db_url)
    monkeypatch.setenv("TMS_BASE_URL", tms.settings.tms_url)
    monkeypatch.setenv("RESCUE_SECRET", tms.settings.secret.decode())
    monkeypatch.setenv("ENABLE_EVAL_HOOKS", "true")
    tms.settings = Settings.from_env()
    with tms.connect() as tms.client:
        tms.now = at(11, 30)
        tms.start()
        tms.turn("today morning")
        tms.turn("yes")
        assert not tms.writes
    monkeypatch.setenv("SLOT_ENDS_IST", "12:00,11:30,20:00")
    with pytest.raises(ValueError):
        Settings.from_env()
