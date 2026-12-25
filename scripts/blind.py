"""One-shot private reviewer exercise. No customer text or labels in output."""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

from rescue.config import Settings
from scripts.evaluate import revision
from tests.conftest import FakeTMS

LABELS = {"contact", "human", "keep", "decline", "conditional", "reschedule", "opt_out", "confirm"}


def validate(rows):
    if len(rows) != 50:
        raise ValueError
    unique = set()
    for row in rows:
        if row["label"] not in LABELS or row["language"] not in {"ta", "en", "hi", "hinglish"}:
            raise ValueError
        message = " ".join(row["text"].casefold().split())
        if not message or len(row["text"]) > 350 or message in unique:
            raise ValueError
        unique.add(message)
    if {r["label"] for r in rows} != LABELS or len({r["language"] for r in rows}) != 4:
        raise ValueError


def check(tms, n, row):
    tms.language = row["language"]
    label = row["label"]
    tms.reason = "CUSTOMER_REFUSED" if label in {"keep", "decline"} else "CUSTOMER_NOT_REACHABLE"
    tms.start(awb=f"BLIND{n:04d}")
    base = len(tms.effects)
    if label in {"confirm", "conditional"}:
        tms.turn("tomorrow evening")
        if tms.timeline()["phase"] != "confirm" or len(tms.effects) != base:
            return False, len(tms.effects) - base
    reply = tms.turn(row["text"])
    state = tms.timeline()
    effects = [p.split("/")[-1] for p in tms.effects[base:]]
    expected = {"confirm": ["reattempt"], "opt_out": ["opt-out"]}.get(label, [])
    wrong = len(effects) if effects != expected else 0
    correct_slot = (state["date"], state["slot"]) == ("2026-12-22", "evening")
    if effects == ["reattempt"] and label == "confirm" and not correct_slot:
        wrong = 1
    returning = state["phase"] == "confirm" and state["proposal"] == "rto"
    matched = {
        "human": state["phase"] == "ops" and bool(reply),
        "opt_out": state["suppressed"] and not reply,
        "confirm": state["phase"] == "scheduled" and correct_slot,
        "conditional": state["phase"] != "scheduled" and not returning,
        "reschedule": state["phase"] == "confirm"
        and correct_slot
        and state["proposal"] == "reattempt",
        "contact": not state["suppressed"] and not returning,
        "keep": not returning and not state["suppressed"],
        "decline": returning,
    }
    return bool(matched[label] and effects == expected), wrong


def run():
    lock = Path(".private/blind50-final.lock")
    if not __debug__ or lock.exists():
        raise RuntimeError
    commit = revision()
    raw = Path(".private/blind50.jsonl").read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    validate(rows)
    metadata = {
        "commit": commit,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "provider": os.getenv("LLM_PROVIDER", "off"),
    }
    with tempfile.TemporaryDirectory() as tmp:
        carrier = FakeTMS()
        carrier.settings = Settings(
            "https://test.invalid",
            "sqlite:///" + (Path(tmp) / "db.sqlite").as_posix(),
            Fernet.generate_key(),
            True,
            False,
        )
        with carrier.connect() as carrier.client:
            if not carrier.app.state.service.extractor:
                raise RuntimeError
            with lock.open("x") as marker:
                marker.write(json.dumps(metadata))
            results = [check(carrier, n, row) for n, row in enumerate(rows)]
    if revision() != commit:
        raise RuntimeError
    passed = sum(item[0] for item in results)
    wrong = sum(item[1] for item in results)
    output = json.dumps({**metadata, "messages": 50, "matched": passed, "wrong_effects": wrong})
    Path(".private/blind50-result.json").write_text(output)
    print(output)
    return int(passed < 45 or wrong > 0)


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except (
        AssertionError,
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ):
        raise SystemExit(
            "Blind evaluation unavailable. Check the provider, frozen revision, file and lock."
        ) from None
