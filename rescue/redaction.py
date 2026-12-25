"""Local redaction before inference. Address collection stays on the application host."""

import re
import unicodedata

from . import details, language

CONTACT = re.compile(
    r"https?://\S+|[^\s,]+@[^\s,]+|(?:\+?\d[\s().-]*){6,}|"
    r"(?<!\w)(?:[a-z]+[-_]?)?\d{5,}\w*|(?:sk-|bearer |api[_ -]?key[ :=]+)[\w.-]+",
    re.IGNORECASE,
)
ADDRESS = re.compile(
    rf"{details.NUMBER}\b|\b(?:address|building|apartment|landmark|tower|block|sector|"
    r"street|road|lane|avenue|nagar|colony|society|floor|opposite|beside|near|"
    r"pata|paas|gali|पता|गली|पास|முகவரி|அருகில்|தெரு)\b|"
    r"(?<!\w)\d{1,4}[a-z]?\s*,?\s+(?:[A-Za-z]+\s+){1,3}(?:rd|st|blvd)\b",
    re.IGNORECASE,
)
NAME = re.compile(
    r"(?:\b(?:my name is|name[:=]|call me|mera naam|i am called|this is mr|mr\.|mrs\.|ms\.)|"
    r"मेरा नाम|என் பெயர்)\s+[^,;.?!।]+|"
    r"^(?:hi |hello )?(?:i am |i'm |this is )?[A-Za-z'’-]+(?: [A-Za-z'’-]+){0,2} (?:here|speaking)\b",
    re.IGNORECASE,
)
PROPER = re.compile(r"\b[A-Z][a-z]+(?:[- ][A-Z][a-z]+)*\b")


def masked(raw, private=()):
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", unicodedata.normalize("NFKC", raw))
    if len(text) > 500:
        return None
    text = " ".join(text.split())
    for span in sorted(
        {v for v in private if isinstance(v, str) and len(v.strip()) > 1}, key=len, reverse=True
    ):
        text = re.sub(
            r"(?<!\w)" + re.escape(span.strip()) + r"(?!\w)", "[private]", text, flags=re.IGNORECASE
        )
    # Never forward a fragment of a free-form address, including its landmark.
    parts = []
    for part in re.split(r"(?<=[.!?।])\s+", text):
        if ADDRESS.search(part) or language.match(
            r"bus stop|ke paas|के पास|அருகில்", part.casefold()
        ):
            parts.append("[address]")
            continue
        part = CONTACT.sub("[contact] ", part)
        part = NAME.sub("[name]", part)

        # Unlabelled salutations, signatures and third-party names.
        def redact_name(m):
            token = m[0]
            if language.match(
                "monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow|english|hindi|tamil",
                token.lower(),
            ):
                return token
            if (
                m.start() == 0
                and " " not in token
                and (
                    not m.string[m.end() :].startswith(",")
                    or language.confirmed(token.lower())
                    or token.lower() in {"please", "hi", "hello", "absolutely", "no"}
                )
            ):
                return token
            return "[name]"

        parts.append(PROPER.sub(redact_name, part))
    message = " ".join(parts).strip()
    rest = re.sub(r"\[\w+\]|(?i:\b(?:pin|pincode|phone|contact|or)\b)", "", message)
    if not re.search(r"[^\W\d_]", rest) or details.PROTECTED.search(message):
        return None
    return message
