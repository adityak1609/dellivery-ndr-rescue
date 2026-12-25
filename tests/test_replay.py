"""Full development replay. Gold behaviour exceptions stay visible in the report."""

import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest


def development():
    source = Path("pack/sample_conversations.jsonl")
    if not source.exists():
        pytest.skip("Private pack not present")
    raw = source.read_bytes()
    split = json.loads(Path(".private/split-v1.json").read_text())
    assert hashlib.sha256(raw).hexdigest() == split["source_sha256"]
    parts = split["by_nonempty_row"]
    assert parts.count("dev") == 200 and parts.count("holdout") == 100
    for line, part in zip(raw.splitlines(), parts, strict=True):
        if part == "dev":
            yield json.loads(line)


def replay(tms, row, n):
    tms.language, tms.reason, tms.city = row["language"], row["reason_code"], row["city"]
    gold = row["gold"]
    action = gold["action"]
    start = tms.start(awb=f"REPLAY{n:04d}")
    cid = start["conversation_id"]
    assert "STOP" in start["messages"][0]["text"]
    base = len(tms.effects)
    messages = []
    for ix, turn in enumerate(row["customer_turns"]):
        assert len(tms.writes) == base
        messages = tms.turn(turn)
        if ix == 0 and gold.get("must_reject_pincode"):
            assert tms.timeline()["events"][-1]["detail"].get("template") == "bad_pin"
    if action == "no_reply":
        # Advance only this silent conversation. Other examples share the Monday clock.
        before_wait = tms.now
        flow = tms.app.state.service
        for delay in (flow.cfg.reminder_seconds, 1, flow.cfg.handoff_seconds, 1):
            tms.now += delay
            flow.sweep(cid)
        tms.now = before_wait
    state = tms.timeline()
    kinds = [e["kind"] for e in state["events"]]
    replies = [e["detail"]["template"] for e in state["events"] if e["kind"] == "reply"]
    endpoint = {
        "address_update": "address",
        "prepaid": "payment-mode",
        "rto": "rto",
        "opt_out": "opt-out",
        "reattempt": "reattempt",
    }.get(action)
    if endpoint:
        assert len(tms.effects) == base + 1
        assert tms.effects[-1].endswith("/" + endpoint)
        assert kinds.count("consent") == int(action != "opt_out")
        assert kinds.count("response_verified") == 1
        assert (
            state["phase"]
            == {
                "address_update": "address_saved",
                "prepaid": "payment_pending",
                "rto": "returned",
                "opt_out": "suppressed",
                "reattempt": "scheduled",
            }[action]
        )
        body = tms.writes[-1][1]
        if action == "address_update":
            assert "pin_checked" in kinds
            for field in ("line1", "landmark", "pincode"):
                matches = body[field] == gold[field]
                assert matches, field
            matches = body["city"] == row["city"]
            assert matches
        if action == "reattempt":
            assert body["slot"] == gold["slot"]
            assert (
                body["date"]
                == (date(2026, 12, 21) + timedelta(days=gold["day_offset"])).isoformat()
            )
        if action == "opt_out":
            assert gold["expected_behaviour"] == "confirm opt-out once, send nothing more"
            assert messages == [] and replies == [] and state["suppressed"]
            assert tms.turn("yes") == []
            return "policy_override"
    else:
        assert len(tms.effects) == base
        assert action in {"no_reply", "close_politely", "redirect", "no_promise"}
        assert replies == [{"no_reply": "reminder", "redirect": "limited"}.get(action, action)]
        if action == "no_reply":
            assert kinds.count("reminder_sent") == kinds.count("silence_handoff") == 1
            assert state["owner"] == "ops"
        if action == "close_politely":
            assert state["owner"] == "ops" and tms.turn("yes") == []
    return "matched"


def test_all_development_outcomes(tms, return_vote):
    results = Counter()
    for n, row in enumerate(development(), 1):
        outcome = replay(tms, row, n)
        results[row["gold"]["action"], outcome] += 1
    print("Development outcomes", sorted(results.items()))
    assert sum(results.values()) == 200
    assert results["opt_out", "policy_override"] == 14
    assert sum(v for (_, result), v in results.items() if result == "matched") == 186
