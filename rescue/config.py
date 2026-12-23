"""Startup configuration. No transport credential is shared between cases."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet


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
        )
