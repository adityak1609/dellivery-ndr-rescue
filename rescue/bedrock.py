"""Bounded Bedrock Converse client for the Mumbai pilot, using a scoped bearer key."""

import json
from datetime import UTC, datetime

import httpx
from sqlalchemy import text

from .intent import SYSTEM, Intent

MODEL = "qwen.qwen3-235b-a22b-2507-v1:0"
ORIGIN = "https://bedrock-runtime.ap-south-1.amazonaws.com"
# Reserve the worst case before *each* POST, even timeouts. 2,000 attempts,
# <= 5,120 input tokens including framing and <= 180 output at Mumbai list
# rates of $0.26/$1.04 per million come to $3.04, leaving room under $5.
ATTEMPTS = 2000
END = datetime(2027, 1, 31, 18, 30, tzinfo=UTC)


class Bedrock:
    def __init__(self, store, key, *, transport=None):
        if not key or not store:
            raise ValueError("Bedrock needs a private key and shared durable storage")
        self.store = store
        self.client = httpx.Client(
            base_url=ORIGIN,
            headers={"Authorization": "Bearer " + key},
            timeout=6,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    def reserve(self):
        if datetime.now(UTC) >= END:
            return False
        # Supported on both PostgreSQL and SQLite. A single shared counter
        # survives restarts and cannot be reset by changing tenants or keys.
        with self.store.engine.begin() as conn:
            return (
                conn.execute(
                    text("""
                INSERT INTO model_allowance (pilot, attempts) VALUES ('jan-2027', 1)
                ON CONFLICT(pilot) DO UPDATE SET attempts=model_allowance.attempts+1
                WHERE model_allowance.attempts < :cap RETURNING attempts
            """),
                    {"cap": ATTEMPTS},
                ).scalar_one_or_none()
                is not None
            )

    def extract(self, data):
        schema = json.dumps(Intent.model_json_schema(), separators=(",", ":"))
        prompt = SYSTEM + " Return one JSON object with no markdown. Schema " + schema
        message = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if len((prompt + message).encode()) > 4096:
            return None, 0, 0
        body = {
            "system": [{"text": prompt}],
            "messages": [{"role": "user", "content": [{"text": message}]}],
            "inferenceConfig": {"maxTokens": 180, "temperature": 0},
        }
        i = o = 0
        for _ in range(2):
            if not self.reserve():
                break
            try:
                result = self.client.post(f"/model/{MODEL}/converse", json=body)
                if 400 <= result.status_code < 500 and result.status_code != 408:
                    break
                result.raise_for_status()
                response = result.json()
                usage = response["usage"]
                i += max(0, int(usage["inputTokens"]))
                o += max(0, int(usage["outputTokens"]))
                if response["stopReason"] != "end_turn":
                    break
                value = response["output"]["message"]["content"][0]["text"]
                return Intent.model_validate_json(value), i, o
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, OverflowError):
                continue
        return None, i, o
