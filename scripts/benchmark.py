"""Run the real-model adversarial suite, counting actual calls and end-to-end turns."""

import math
import os
import time

import pytest

from rescue.intent import Extractor
from rescue.service import Rescue


class Meter:
    def __init__(self):
        self.turns = []
        self.inputs = self.outputs = self.failures = self.calls = 0

    def pytest_configure(self, config):
        original = Rescue.turn
        classify = Extractor.extract

        def measured(client, *args, **kwargs):
            start = time.perf_counter()
            result = original(client, *args, **kwargs)
            self.turns.append((time.perf_counter() - start) * 1000)
            return result

        def counted(provider, data):
            intent, i, o = classify(provider, data)
            self.inputs += i
            self.outputs += o
            self.failures += int(intent is None)
            self.calls += 1
            return intent, i, o

        Rescue.turn = measured
        Extractor.extract = counted


if __name__ == "__main__":
    if not os.getenv("LLM_PROVIDER"):
        raise SystemExit("Configure a real model first.")
    meter = Meter()
    result = pytest.main(["tests/test_adversarial.py", "--tb=line"], plugins=[meter])
    if not meter.turns or meter.calls == meter.failures:
        raise SystemExit("No validated model calls")
    print(
        "Turns",
        len(meter.turns),
        "p95_ms",
        round(sorted(meter.turns)[math.ceil(len(meter.turns) * 0.95) - 1]),
        "calls",
        meter.calls,
        "fallbacks",
        meter.failures,
        "input",
        meter.inputs,
        "output",
        meter.outputs,
    )
    raise SystemExit(result or int(meter.failures > 0))
