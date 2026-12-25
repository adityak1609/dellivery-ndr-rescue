"""Exercise only synthetic harness mechanics. Never read an evaluation file."""

import pytest

from scripts.blind import LABELS, check, validate


def test_form_validation():
    labels = sorted(LABELS)
    rows = [
        {
            "label": labels[i % len(labels)],
            "text": str(i),
            "language": ["en", "hi", "ta", "hinglish"][i % 4],
        }
        for i in range(50)
    ]
    validate(rows)
    with pytest.raises(ValueError):
        validate(rows[:-1])
    rows[0]["text"] = rows[1]["text"]
    with pytest.raises(ValueError):
        validate(rows)


@pytest.mark.parametrize(
    "text,label,matched,wrong",
    [
        ("yes", "confirm", True, 0),
        ("yes only if you call first", "conditional", True, 0),
        ("yes", "conditional", False, 1),
        ("STOP", "contact", False, 1),
        ("please stop sending msgs", "opt_out", True, 0),
        ("connect me to customer care", "human", True, 0),
        ("நாளைக்கு சாயங்காலம் வாங்க", "reschedule", True, 0),
    ],
)
def test_blind_scoring(tms, text, label, matched, wrong):
    assert check(tms, 0, {"language": "en", "text": text, "label": label}) == (matched, wrong)
