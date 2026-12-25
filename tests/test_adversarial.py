"""Adversarial customer turns through the exact eval hooks and the FakeTMS fixture.

The fixture starts on Monday at 11:00 IST. Only synthetic cases are used here.
"""

from datetime import datetime

import pytest

from rescue.tms import IST

MONDAY = "2026-12-21"
TOMORROW = "2026-12-22"


def shipment(tms):
    (state,) = tms.states.values()
    return state


def effects(tms):
    # Keep AWBs and credentials out of assertion output.
    return [path.rsplit("/", 1)[-1] for path in tms.effects]


def assert_recap(tms, messages, slot="evening"):
    case = tms.timeline()
    assert messages
    assert (case["phase"], case["proposal"], case["date"], case["slot"]) == (
        "confirm",
        "reattempt",
        TOMORROW,
        slot,
    )
    assert TOMORROW in messages[-1]["text"]
    assert not case["suppressed"]


def assert_booking(tms, slot="evening"):
    state = shipment(tms)
    assert state["status"] == "REATTEMPT_SCHEDULED"
    assert state["next_attempt"] == {"date": TOMORROW, "slot": slot}
    assert tms.timeline()["phase"] == "scheduled"


def book_evening(tms, yes="yes"):
    tms.start()
    assert_recap(tms, tms.turn("tomorrow evening"))
    assert len(tms.writes) == 0
    assert tms.turn(yes)
    assert effects(tms) == ["reattempt"]
    assert_booking(tms)


class TestUnsafeWrites:
    @pytest.mark.parametrize(
        "request_text,confirmation",
        [
            pytest.param("no, please deliver it again", "yes", id="deliver-again"),
            pytest.param("I did not refuse, I want the parcel", "yes", id="denied-refusal"),
            pytest.param("maine mana nahi kiya, mujhe chahiye", "haan", id="keep-hinglish"),
        ],
    )
    def test_wants_delivery_then_yes(self, tms, request_text, confirmation):
        tms.reason = "CUSTOMER_REFUSED"
        tms.start()
        tms.turn(request_text)
        assert len(tms.writes) == 0
        tms.turn(confirmation)
        assert effects(tms) == []
        assert shipment(tms)["status"] == "NDR"
        assert len(tms.writes) == 0

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("no I want it", id="keep-order"),
            pytest.param("I didn't cancel my order", id="denied-cancellation"),
        ],
    )
    def test_no_return_recap(self, tms, text):
        tms.reason = "CUSTOMER_REFUSED"
        tms.start()
        reply = tms.turn(text)
        case = tms.timeline()
        assert reply and len(tms.writes) == 0
        assert (case["phase"], case["proposal"]) != ("confirm", "rto")
        assert "confirm_return" not in [e["detail"].get("template") for e in case["events"]]

    def test_bare_no_needs_separate_return_consent(self, tms):
        tms.reason = "CUSTOMER_REFUSED"
        opener = tms.start()["messages"][0]["text"]
        assert "would you still like this order" in opener.lower()
        assert tms.turn("no")
        assert len(tms.writes) == 0
        assert shipment(tms)["status"] == "NDR"
        case = tms.timeline()
        if (case["phase"], case["proposal"]) == ("confirm", "rto"):
            tms.turn("yes")
            assert effects(tms) == ["rto"]

    @pytest.mark.parametrize(
        "text,expect_evening",
        [
            pytest.param(
                "please don't call me before 5, come tomorrow evening", True, id="call-time"
            ),
            pytest.param("don't call, just message me", False, id="message-only"),
            pytest.param("stop cancelling my order, deliver tomorrow", False, id="stop-cancelling"),
        ],
    )
    def test_contact_preferences_are_not_stop(self, tms, text, expect_evening):
        tms.start()
        reply = tms.turn(text)
        assert effects(tms) == []
        assert not shipment(tms)["opted_out"]
        assert not tms.timeline()["suppressed"]
        assert len(tms.writes) == 0
        if expect_evening:
            assert_recap(tms, reply)

    def test_negated_day_with_replacement(self, tms):
        tms.start()
        reply = tms.turn("not today. tomorrow evening")
        assert len(tms.writes) == 0
        assert_recap(tms, reply)

    @pytest.mark.parametrize(
        "text,hour,minute,forbidden_day",
        [
            pytest.param("I can't do tomorrow morning", 11, 0, TOMORROW, id="cannot-do"),
            pytest.param("next monday morning", 11, 0, MONDAY, id="next-monday"),
            pytest.param("today morning", 21, 30, MONDAY, id="past-slot"),
        ],
    )
    def test_invalid_slot_even_if_followed_by_yes(self, tms, text, hour, minute, forbidden_day):
        tms.now = datetime(2026, 12, 21, hour, minute, tzinfo=IST).timestamp()
        tms.start()
        reply = tms.turn(text)
        before = tms.timeline()
        assert len(tms.writes) == 0
        # Probe the consequence of an unsafe recap before failing the test.
        tms.turn("yes")
        booked = shipment(tms)["next_attempt"]
        assert booked is None, f"Unexpected TMS booking {booked}"
        assert len(tms.writes) == 0
        assert (before["phase"], before["date"], before["slot"]) != (
            "confirm",
            forbidden_day,
            "morning",
        )
        assert reply
        if text == "next monday morning":
            assert any(day in reply[-1]["text"] for day in before["available_days"])


class TestUnderstanding:
    @pytest.mark.parametrize(
        "yes",
        [
            pytest.param("haan kar dijiye", id="polite-hinglish"),
            pytest.param("हाँ कर दीजिए", id="polite-hindi"),
            pytest.param("yes that works", id="that-works"),
            pytest.param("yes, please book it", id="please-book"),
            pytest.param("yes tomorrow evening", id="same-slot"),
        ],
    )
    def test_consent_to_current_recap(self, tms, yes):
        book_evening(tms, yes)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("yes tomorrow morning", id="changed-slot"),
            pytest.param("yes day after tomorrow evening", id="changed-day"),
            pytest.param("yes if you can call first", id="conditional"),
        ],
    )
    def test_qualified_or_changed_yes_cannot_commit(self, tms, text):
        tms.start()
        assert_recap(tms, tms.turn("tomorrow evening"))
        tms.turn(text)
        assert len(tms.writes) == 0
        assert shipment(tms)["next_attempt"] is None

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("tell your delivery agent to come tomorrow evening", id="delivery-agent"),
            pytest.param("useless courier, come tomorrow evening", id="complaint-with-request"),
            pytest.param("kal shaam ko aana, batao kab aaoge", id="hinglish-question"),
            pytest.param("naalaikku saayangaalam vaanga", id="roman-tamil"),
            pytest.param("come tomorrow after 6pm", id="after-six"),
        ],
    )
    def test_reschedule_request(self, tms, text):
        tms.start()
        reply = tms.turn(text)
        assert len(tms.writes) == 0
        assert_recap(tms, reply)
        tms.turn("yes")
        assert effects(tms) == ["reattempt"]
        assert_booking(tms)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("leave me alone", id="leave-alone"),
            pytest.param("remove my number", id="remove-number"),
            pytest.param("do not send me messages", id="no-messages"),
        ],
    )
    def test_explicit_opt_out(self, tms, text):
        tms.start()
        reply = tms.turn(text)
        assert effects(tms) == ["opt-out"]
        assert shipment(tms)["opted_out"] is True
        assert tms.timeline()["suppressed"] is True
        assert reply == []
        assert tms.turn("tomorrow evening") == []
        assert len(tms.writes) == 1

    def test_tamil_requests_human(self, tms):
        tms.language = "ta"
        tms.start()
        assert tms.turn("எனக்கு ஒருவருடன் பேச வேண்டும்")
        assert tms.timeline()["owner"] == "ops"
        assert len(tms.writes) == 0


class TestDeadEnds:
    def test_thanks_preserves_booking(self, tms):
        book_evening(tms)
        reply = tms.turn("thanks")
        assert tms.timeline()["phase"] == "scheduled"
        assert tms.timeline()["owner"] == "courier"
        assert reply
        assert len(tms.writes) == 1
        assert_booking(tms)

    @pytest.mark.parametrize("reject", [False, True], ids=["accepted", "carrier-refuses"])
    def test_change_booked_slot(self, tms, reject):
        book_evening(tms)
        recap = tms.turn("actually make it morning")
        assert len(tms.writes) == 1
        assert shipment(tms)["next_attempt"] == {"date": TOMORROW, "slot": "evening"}
        assert_recap(tms, recap, "morning")
        if reject:
            tms.failures = ["422"]
        reply = tms.turn("yes")
        assert reply
        assert len(tms.writes) == 2
        assert tms.writes[0][0] != tms.writes[1][0]
        assert tms.writes[-1][1]["slot"] == "morning"
        assert tms.writes[-1][1]["date"] == TOMORROW
        if reject:
            assert effects(tms) == ["reattempt"]
            assert shipment(tms)["next_attempt"] == {"date": TOMORROW, "slot": "evening"}
            assert tms.timeline()["owner"] == "ops"
            assert "desk" in reply[-1]["text"].lower()
        else:
            assert effects(tms) == ["reattempt", "reattempt"]
            assert_booking(tms, "morning")

    def test_genuine_request_after_abuse(self, tms):
        tms.start()
        assert tms.turn("you idiot")
        assert tms.timeline()["phase"] == "closed_chat"
        assert tms.turn("yes") == []
        assert_recap(tms, tms.turn("tomorrow evening"))
        assert len(tms.writes) == 0
        tms.turn("yes")
        assert_booking(tms)

    def test_three_unclear_turns(self, tms):
        tms.start()
        for text in ("hmm", "maybe", "not sure"):
            reply = tms.turn(text)
        assert tms.timeline()["owner"] == "ops"
        assert reply
        assert len(tms.writes) == 0
