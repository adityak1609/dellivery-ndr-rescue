"""Startup configuration. No transport credential is shared between cases."""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Brand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    tone: Literal["neutral", "warm"] = "neutral"
    actions: frozenset[Literal["reattempt", "address", "payment-mode", "rto"]] = frozenset(
        {"reattempt", "address", "payment-mode", "rto"}
    )
    languages: tuple[Literal["en", "hi", "hinglish", "ta"], ...] = Field(
        default=("en", "hi", "hinglish", "ta"), min_length=1
    )


def policies(value):
    parsed = TypeAdapter(dict[str, Brand]).validate_json(value)
    output = {k.strip().casefold(): v for k, v in parsed.items()}
    if len(output) != len(parsed) or "" in output:
        raise ValueError("Use distinct, nonempty brand names.")
    return output


DEFAULT_BRAND = Brand()


def slot_ends_ist(value: str) -> tuple[int, int, int]:
    times = [item.strip() for item in value.split(",")]
    if len(times) != 3 or not all(
        re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00", item) for item in times
    ):
        raise ValueError("SLOT_ENDS_IST requires three HH:MM times.")
    morning, afternoon, evening = (int(t[:2]) * 60 + int(t[3:]) for t in times)
    if not 0 < morning < afternoon < evening:
        raise ValueError("SLOT_ENDS_IST must increase from morning through evening.")
    return morning, afternoon, evening


DEFAULT_SLOT_ENDS = "12:00,16:00,20:00"


@dataclass(frozen=True)
class Settings:
    tms_url: str
    db_url: str = field(repr=False)
    secret: bytes = field(repr=False)
    eval_enabled: bool = False
    demo_enabled: bool = False
    approval_brands: frozenset[str] = frozenset()
    ops_token: str = field(default="", repr=False)
    reminder_seconds: int = 1200
    handoff_seconds: int = 2400
    feed_key: str = field(default="", repr=False)
    webhook_token: str = field(default="", repr=False)
    brands: dict[str, Brand] = field(default_factory=dict)
    slot_ends: tuple[int, int, int] = slot_ends_ist(DEFAULT_SLOT_ENDS)

    def brand(self, name):
        return self.brands.get(name.strip().casefold(), DEFAULT_BRAND)

    @classmethod
    def from_env(cls):
        hooks = os.getenv("ENABLE_EVAL_HOOKS", "").lower() == "true"
        demo = os.getenv("ENABLE_DEMO", "").lower() == "true"
        base = os.getenv("TMS_BASE_URL", "").strip().rstrip("/")
        feed = os.getenv("FEED_TMS_KEY", "")
        if feed and (
            not os.getenv("OPS_TOKEN")
            or not feed.isascii()
            or not feed.isprintable()
            or " " in feed
        ):
            raise ValueError("Feed ingestion requires a valid feed credential and OPS_TOKEN.")
        if hooks or feed:
            u = urlsplit(base)
            local = u.hostname in {"127.0.0.1", "localhost", "::1"}
            if (
                not u.hostname
                or u.username
                or u.password
                or u.query
                or u.fragment
                or (u.scheme != "https" and not (local and u.scheme == "http"))
            ):
                raise ValueError("Set TMS_BASE_URL to a trusted HTTPS endpoint.")
        url = os.getenv("DATABASE_URL", "")
        if not url or url == "sqlite:///.private/rescue.sqlite":
            Path(".private").mkdir(exist_ok=True)
            url = "sqlite:///.private/rescue.sqlite"
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url[len(prefix) :]
        secret = os.getenv("RESCUE_SECRET", "").encode()
        if not secret:
            if hooks or feed or os.getenv("OPS_TOKEN") or not url.startswith("sqlite"):
                raise ValueError("Set a persistent RESCUE_SECRET before enabling the API.")
            # An isolated demo never handles real TMS credentials.
            secret = Fernet.generate_key()
        Fernet(secret)
        brands = json.loads(os.getenv("DESK_APPROVAL_BRANDS", "[]"))
        if not isinstance(brands, list) or not all(isinstance(x, str) for x in brands):
            raise ValueError("DESK_APPROVAL_BRANDS must be a JSON array of brand names.")
        reminder = int(os.getenv("REMINDER_AFTER_SECONDS", "1200"))
        handoff = int(os.getenv("HANDOFF_AFTER_REMINDER_SECONDS", "2400"))
        if reminder < 1 or handoff < 1:
            raise ValueError("Reminder and handoff delays must be positive.")
        return cls(
            base,
            url,
            secret,
            hooks,
            demo,
            frozenset(x.casefold().strip() for x in brands),
            os.getenv("OPS_TOKEN", ""),
            reminder,
            handoff,
            feed,
            os.getenv("FEED_WEBHOOK_TOKEN", ""),
            policies(os.getenv("BRAND_POLICIES") or "{}"),
            slot_ends_ist(os.getenv("SLOT_ENDS_IST", DEFAULT_SLOT_ENDS)),
        )
