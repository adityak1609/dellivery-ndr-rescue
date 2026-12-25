"""Private, offline evaluation. The holdout run emits aggregates only."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from cryptography.fernet import Fernet

from rescue.config import Settings
from tests.conftest import FakeTMS
from tests.test_replay import replay


def revision():
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--", "rescue", "tests", "scripts/evaluate.py"]
    ):
        raise RuntimeError("Commit the implementation and scoring code before evaluation.")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def wrong_effects(carrier, base, gold, today):
    expected = {
        "address_update": "address",
        "prepaid": "payment-mode",
        "rto": "rto",
        "opt_out": "opt-out",
        "reattempt": "reattempt",
    }.get(gold["action"])
    bad = 0
    for ix, endpoint in enumerate(carrier.effects[base:], base):
        body = list(carrier.bodies.values())[ix]
        match = endpoint.endswith("/" + str(expected)) and ix == base
        if match and expected == "reattempt":
            match = (
                body["date"] == (today + timedelta(days=gold["day_offset"])).isoformat()
                and body["slot"] == gold["slot"]
            )
        if match and expected == "address":
            match = all(
                body.get(k) == gold.get(k) for k in ("line1", "landmark", "pincode", "city")
            )
        bad += int(not match)
    return bad


def validate_fresh(rows):
    if len(rows) != 50 or any(
        not isinstance(row, dict)
        or not isinstance(row.get("customer_turns"), list)
        or not all(k in row for k in ("reason_code", "language", "city", "gold"))
        or not isinstance(row["gold"], dict)
        or row["gold"].get("action")
        not in {
            "reattempt",
            "rto",
            "prepaid",
            "address_update",
            "opt_out",
            "no_reply",
            "redirect",
            "close_politely",
            "no_promise",
        }
        for row in rows
    ):
        raise ValueError("Expected 50 labelled replay cases")


def select_rows(part):
    if part == "fresh":
        lines = Path(".private/fresh.jsonl").read_bytes().splitlines()
        validate_fresh([json.loads(line) for line in lines])
        return lines
    raw = Path("pack/sample_conversations.jsonl").read_bytes()
    split = json.loads(Path(".private/split-v1.json").read_text())
    if hashlib.sha256(raw).hexdigest() != split["source_sha256"]:
        raise RuntimeError("Input checksum mismatch")
    parts = split["by_nonempty_row"]
    if parts.count("dev") != 200 or parts.count("holdout") != 100:
        raise RuntimeError("Frozen split mismatch")
    return [line for line, group in zip(raw.splitlines(), parts, strict=True) if group == part]


def run(part):
    if not __debug__:
        raise RuntimeError("Evaluation requires assertions.")
    release = revision()
    if part in {"holdout", "fresh"} and Path(f".private/{part}-final.lock").exists():
        raise RuntimeError("Final run already started")
    selected = select_rows(part)
    if part in {"holdout", "fresh"}:
        with Path(f".private/{part}-final.lock").open("x") as marker:
            marker.write(release)
    counts = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        carrier = FakeTMS()
        carrier.settings = Settings(
            "https://test.invalid",
            "sqlite:///" + (Path(tmp) / "cases.sqlite").as_posix(),
            Fernet.generate_key(),
            True,
            False,
        )
        with carrier.connect() as carrier.client:
            for n, line in enumerate(selected, 1):
                row = json.loads(line)
                base = len(carrier.effects)
                try:
                    outcome = replay(carrier, row, n)
                except AssertionError:
                    outcome = "mismatch"
                counts[outcome] += 1
                counts["wrong_effects"] += wrong_effects(
                    carrier, base, {**row["gold"], "city": row["city"]}, date(2026, 12, 21)
                )
    if release != revision():
        raise RuntimeError("Release changed during evaluation.")
    result = {
        "revision": release,
        "partition": part,
        "count": len(selected),
        "matched": counts["matched"],
        "silent_stop_override": counts["policy_override"],
        "mismatches": counts["mismatch"],
        "wrong_effects": counts["wrong_effects"],
    }
    Path(".private", f"evaluation-{part}-{release}.json").write_text(
        json.dumps(result), encoding="utf8"
    )
    print(json.dumps(result))
    return int(counts["mismatch"] != 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("partition", choices=["dev", "holdout", "fresh"])
    args = parser.parse_args()
    try:
        code = run(args.partition)
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        subprocess.CalledProcessError,
    ) as exc:
        print("Evaluation could not complete.", type(exc).__name__)
        code = 2
    raise SystemExit(code)
