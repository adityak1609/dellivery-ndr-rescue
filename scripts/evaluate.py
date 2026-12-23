"""Private, offline evaluation. The holdout run emits aggregates only."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from collections import Counter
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


def run(part):
    if not __debug__:
        raise RuntimeError("Evaluation requires assertions.")
    release = revision()
    raw = Path("pack/sample_conversations.jsonl").read_bytes()
    split = json.loads(Path(".private/split-v1.json").read_text())
    if hashlib.sha256(raw).hexdigest() != split["source_sha256"]:
        raise RuntimeError("Input checksum mismatch")
    parts = split["by_nonempty_row"]
    if parts.count("dev") != 200 or parts.count("holdout") != 100:
        raise RuntimeError("Frozen split mismatch")
    selected = [line for line, group in zip(raw.splitlines(), parts, strict=True) if group == part]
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
                try:
                    outcome = replay(carrier, json.loads(line), n)
                except AssertionError:
                    outcome = "mismatch"
                counts[outcome] += 1
    if release != revision():
        raise RuntimeError("Release changed during evaluation.")
    result = {
        "revision": release,
        "partition": part,
        "count": len(selected),
        "matched": counts["matched"],
        "silent_stop_override": counts["policy_override"],
        "mismatches": counts["mismatch"],
    }
    Path(".private", f"evaluation-{part}-{release}.json").write_text(
        json.dumps(result), encoding="utf8"
    )
    print(json.dumps(result))
    return int(counts["mismatch"] != 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("partition", choices=["dev", "holdout"])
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
