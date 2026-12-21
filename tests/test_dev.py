"""Private inputs optional. Only the locked dev partition may be decoded here."""

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest


def test_reschedule_development_examples(tms):
    path = Path("pack/sample_conversations.jsonl")
    if not path.exists():
        pytest.skip("Private development pack is absent")
    data = path.read_bytes()
    manifest = json.loads(Path(".private/split-v1.json").read_text())
    assert hashlib.sha256(data).hexdigest() == manifest["source_sha256"]
    parts = manifest["by_nonempty_row"]
    assert parts.count("dev") == 200 and parts.count("holdout") == 100
    n = 0
    for line, part in zip(data.splitlines(), parts, strict=True):
        if part != "dev":
            continue
        row = json.loads(line)
        gold = row["gold"]
        if gold["action"] != "reattempt":
            continue
        n += 1
        tms.language = row["language"]
        tms.reason = row["reason_code"]
        tms.start(awb=f"DEV{n:04d}")
        ask, yes = row["customer_turns"]
        tms.turn(ask)
        assert len(tms.writes) == n - 1
        tms.turn(yes)
        assert len(tms.effects) == n
        expected = date(2026, 12, 21) + timedelta(days=gold["day_offset"])
        assert tms.writes[-1][1]["date"] == expected.isoformat()
        assert tms.writes[-1][1]["slot"] == gold["slot"]
    assert n == 64
