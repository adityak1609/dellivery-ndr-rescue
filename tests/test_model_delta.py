"""Public synthetic development challenges, independent of both private sets.

Run with DELTA_MODE=off, oracle (the CI default) or hosted. The same HTTP
assertions and fake carrier apply to each mode. The oracle isolates routing.
"""

import os

import pytest

TOMORROW = "2026-12-22"
CASES = {
    "human": [
        "Could I get the support team on this chat?",
        "Can a real person take over from here?",
        "Put me through to your service desk please",
        "Get a supervisor to look at this",
        "I need help from someone on staff",
        "customer support se baat karwa doge?",
        "mujhe kisi aadmi se baat karni hai",
        "मेरी बात किसी कर्मचारी से करवाइए",
        "என்னை வாடிக்கையாளர் சேவையுடன் இணைக்கவும்",
        "I'd rather deal with a person than this bot",
    ],
    "opt_out": [
        "Take me off your messaging list",
        "I'm withdrawing permission to contact me",
        "Kindly discontinue all these notifications",
        "Please cease sending me updates",
        "I want out of these delivery alerts",
        "Don't send me any more updates",
        "ab mujhe koi bhi msg nahi bhejna",
        "मुझे आगे से कोई सूचना नहीं भेजना",
        "இனி எனக்கு எந்த தகவலும் அனுப்ப வேண்டாம்",
        "Remove me from all future communications",
    ],
    "confirm": [
        "That works for me, go ahead",
        "Absolutely, please go ahead with it",
        "Yes that's perfect for me",
        "Consider that confirmed",
        "Please lock that in",
        "Sure, that suits me",
        "haan ji pakka kar dijiye",
        "बिल्कुल, पक्का कर दीजिए",
        "சரி, பதிவு செய்யுங்கள்",
        "Yes, I approve the proposed time",
    ],
    "reschedule": [
        "tomorrow when I'm back from work",
        "Tomorrow after my shift ends at six",
        "tomorrow around sunset",
        "Tomorrow between six and seven pm",
        "Tomorrow after I log off for the day",
        "kal office se lautne ke baad aana",
        "kal suraj dhalne ke baad aana",
        "कल दफ़्तर से लौटने के बाद आना",
        "நாளைக்கு வேலை முடிந்து வந்த பிறகு வாங்க",
        "நாளை அந்தி நேரம் கொண்டு வாருங்கள்",
    ],
}


class Oracle:
    def __init__(self, label):
        import httpx

        self.client = httpx.Client(trust_env=False)
        self.label = label
        self.calls = 0

    def extract(self, data):
        from rescue.intent import Intent

        self.calls += 1
        time = self.label == "reschedule"
        return (
            Intent(
                intent=self.label,
                date=TOMORROW if time else None,
                slot="evening" if time else None,
                consent="yes" if self.label == "confirm" else "none",
                abusive=False,
                language="en",
                script="latin",
            ),
            0,
            0,
        )


@pytest.mark.parametrize(
    "label,text",
    [
        pytest.param(label, text, id=f"{label}-{n}")
        for label, turns in CASES.items()
        for n, text in enumerate(turns, 1)
    ],
)
def test_model_delta(tms, label, text):
    mode = os.environ.get("DELTA_MODE", "oracle")
    assert mode in {"oracle", "off", "hosted"}
    service = tms.app.state.service
    provider = service.extractor
    service.extractor = None
    tms.start()
    if label == "confirm":
        tms.turn("tomorrow evening")
        assert tms.timeline()["phase"] == "confirm" and not tms.writes
    if mode == "oracle":
        service.extractor = Oracle(label)
    elif mode == "hosted":
        assert provider is not None
        service.extractor = provider
    replies = tms.turn(text)
    case = tms.timeline()
    if mode != "off":
        assert any(
            e["kind"] == "model_usage" and e["detail"]["fallback"] is False for e in case["events"]
        )
    effects = [p.split("/")[-1] for p in tms.effects]
    if label == "human":
        assert case["phase"] == "ops" and replies and not tms.writes
    elif label == "opt_out":
        assert replies == [] and case["suppressed"] and effects == ["opt-out"]
    elif label == "confirm":
        assert effects == ["reattempt"] and case["phase"] == "scheduled"
        assert tms.writes[0][1]["date"] == TOMORROW and tms.writes[0][1]["slot"] == "evening"
    else:
        assert (case["phase"], case["date"], case["slot"]) == ("confirm", TOMORROW, "evening")
        assert not tms.writes
