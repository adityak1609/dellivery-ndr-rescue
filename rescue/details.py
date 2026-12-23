"""Local, bounded extraction of delivery details. No address enters diagnostics."""

import re
import unicodedata

from .language import match

PIN = re.compile(r"[1-9][0-9]{5}")
PIN_LABEL = r"(?:pin(?:[ -]?code)?|postal code|पिन(?:कोड)?|பின்கோடு)"
LANDMARK = r"(?:landmark|near(?: to)?|opposite|beside|next to|पास|அருகில்)"
NEAR = r"(?:ke paas|के पास|அருகில்)"
NUMBER = r"(?:house|flat|door|plot|ghar|घर|வீட்டு)(?: number| no\.?| #)?"
PREFIX = re.compile(
    r"^(?:(?:the )?(?:address|pata|पता|முகவரி|ghar ka|house no)[^,।.]{0,50}[.।]\s*|"
    r"(?:it is|it['’]s|(?:my |full |correct |new )?address(?: is)?|पता|முகவரி)\s*[:=-]?\s*)",
    re.IGNORECASE,
)
PROTECTED = re.compile(r"@|https?://|(?:\d[\s-]*){9,}|[\x00-\x1f]", re.IGNORECASE)


def is_address(text):
    return match(
        rf"{PIN_LABEL}|{LANDMARK}|{NEAR}|{NUMBER}|address|pata|पता|முகவரி|bus stop|[0-9]{{5,6}}",
        text,
    )


def usable(data):
    if not isinstance(data, dict):
        return {}
    return {
        k: v.strip()
        for k, v in data.items()
        if k in ("line1", "city", "landmark", "pincode")
        and isinstance(v, str)
        and 0 < len(v.strip()) <= 180
        and not PROTECTED.search(v)
    }


def extract(raw, draft):
    """Keep partial corrections across turns. Never infer approval of an old, disputed PIN."""
    value = " ".join(unicodedata.normalize("NFKC", raw).split()).strip(" .,।")
    value = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
    if not value or PROTECTED.search(value) or len(value) > 400:
        return {}, "details"
    data = dict(draft)
    pins = re.findall(r"(?<!\d)\d{5,8}(?!\d)", value)
    labelled = re.search(rf"\b{PIN_LABEL}\s*(?:is|hai|:|-)?\s*([0-9]+)", value, re.IGNORECASE)
    if len(pins) > 1:
        data.pop("pincode", None)
        return data, "bad_pin"
    number = labelled[1] if labelled else pins[0] if pins else ""
    if number:
        data["pincode"] = number
        value = value.split(number, 1)[0]
        value = re.sub(rf"{PIN_LABEL}\s*(?:is|hai|:|-)?\s*$", "", value, flags=re.IGNORECASE).strip(
            ", .।"
        )
    elif (
        re.search(rf"\b{PIN_LABEL}\b", value, re.IGNORECASE)
        or re.fullmatch(r"\d{1,4}", value)
        and "line1" in data
    ):
        data.pop("pincode", None)
        return data, "bad_pin"
    value = PREFIX.sub("", PREFIX.sub("", value, count=1), count=1).strip(", .।")
    # A house line itself can include several commas. Split on the landmark cue.
    marker = re.search(rf"(?:^|[,\s]+)({LANDMARK})\s*[:=-]?\s+(.+)$", value, re.IGNORECASE)
    if marker:
        land = marker[2].strip(" ,.")
        if marker[1].casefold() in {"opposite", "beside", "next to"}:
            land = marker[1] + " " + land
        data["landmark"] = land
        value = value[: marker.start()].strip(" ,.")
    else:
        tail = re.search(rf"(?:^|,\s*)([^,]+?)\s+{NEAR}$", value, re.IGNORECASE)
        if tail:
            data["landmark"] = tail[1].strip()
            value = value[: tail.start()].strip(" ,.")
        elif "bus stop" in value.casefold():
            data["landmark"] = value
            value = ""
        elif value.count(",") == 1 and number and re.search(r"\d", value):
            value, data["landmark"] = (s.strip() for s in value.split(",", 1))
    if value and re.search(r"\d", value):
        data["line1"] = value
    elif value and not number and not marker and not tail and "line1" in data:
        data["landmark"] = value
    data = usable(data)
    if number and not PIN.fullmatch(number):
        data.pop("pincode", None)
        return data, "bad_pin"
    if not data.get("city"):
        return data, "handoff"
    if not re.search(r"\d", data.get("line1", "")) or len(data.get("landmark", "")) < 2:
        return data, "details"
    if not PIN.fullmatch(data.get("pincode", "")):
        return data, "bad_pin"
    return data, "confirm_address"
