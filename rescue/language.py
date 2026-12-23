"""Deterministic slot extraction and reviewed copy. No free text is sent to a model."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

LANG = ("en", "hi", "hinglish", "ta")
SLOTS = ("morning", "afternoon", "evening")


def clean(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[\u200b-\u200f\ufeff]", "", text).split()).strip(" \n.,!?।")


def match(pattern, text):
    # A combining mark is part of a word in Indic scripts.
    return bool(
        re.search(
            r"(?<![\w\u0900-\u097f\u0b80-\u0bff])(?:"
            + pattern
            + r")(?![\w\u0900-\u097f\u0b80-\u0bff])",
            text,
        )
    )


def opt_out(text):
    stripped = re.sub(r"\b(?:bus|metro|auto|tram|taxi|train|next)\s+stop\b", "", text)
    return match(
        r"stop(?:\s+(?:messaging|messages|contacting))?|unsubscribe|opt[ -]?out|"
        r"(?:do not|don't|dont|never) (?:text|contact|message|call|msg)(?: me)?|"
        r"(?:message|msg|messages|sms|call|sampark) (?:mat (?:karo|karna|bhejo)|band (?:karo|kar do))|"
        r"band karo|rok do|bas karo|बंद कर(?:ें|ो| दो)|रोक(?:ो| दें| दो)|"
        r"(?:संदेश|मैसेज|कॉल) (?:मत भेजो|न भेजें|मत करो|बंद)|"
        r"நிறுத்து(?:ங்கள்|ங்க|வும்)?|செய்தி வேண்டாம்|அனுப்பாதீர்கள்|"
        r"niruth(?:u|unga|ungal)|message venam|msg venam|message anuppathinga",
        stripped,
    )


def confirmed(text):
    # Closed grammar. A yes with a new date, an instruction or a condition is never consent.
    words = re.sub(r"[,!.।?]+", " ", text)
    return bool(
        re.fullmatch(
            r"(?:yes|y|yeah|yep|ok(?:ay)?|sure|correct|confirm(?:ed)?|please confirm|book it|"
            r"haan+|han+|ha+n?|ji haan|theek hai|sahi hai|हाँ|हां|जी|सही है|ठीक है|"
            r"ஆம்|ஆமாம்|சரி|seri|aam(?:a+m?)?|sari)"
            r"(?: (?:please|correct|confirm|book it|do it|go ahead|that's right|ji|sahi hai|"
            r"theek hai|kar do|सही है|ठीक है|कर दो|சரி|seri|sari))?",
            " ".join(words.split()),
        )
    )


def language(text, previous):
    if re.search(r"[\u0b80-\u0bff]", text) or match(
        "tamil|naalai|naalaiku|naalaikku|indru|kaalai|madhiyam|maalai|aama|seri", text
    ):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text) or text in {"hindi", "in hindi"}:
        return "hi"
    if match("hinglish|kal|aaj|parso|parson|subah|shaam|dopahar|haan|nahi|chahiye|paas", text):
        return "hi" if previous == "hi" and "hinglish" not in text else "hinglish"
    if match("english|tomorrow|today|morning|afternoon|evening|deliver|delivery", text):
        return "en"
    return previous if previous in LANG else "en"


def valid_day(value, today):
    return today <= value <= today + timedelta(days=3) and value.weekday() != 6


def options(today):
    return [d for i in range(4) if valid_day(d := today + timedelta(days=i), today)]


@dataclass(frozen=True)
class Choice:
    day: str | None
    slot: str | None
    invalid: bool = False


def choice(text: str, today: date) -> Choice:
    dates = set()
    # Consume longer phrases first, so 'day after tomorrow' cannot match two days.
    days = {
        2: r"(?:the )?day after tomorrow|day after tmrw|parso+n?|परसों|परसो|நாளை மறுநாள்|நாளைமறுநாள்|naalai marunaal",
        1: r"tomorrow|tom+or+ow|tmr|tmrw|kal|कल|நாளை|நாளைக்கு|naalai|naalaiku|naalaikku",
        0: r"today|aaj|आज|இன்று|இன்னைக்கு|indru|innaiku",
        3: r"in (?:three|3) days|3 days later|तीन दिन बाद|teen din baad",
    }
    remaining = text
    for offset, pattern in days.items():
        if match(pattern, remaining):
            dates.add(today + timedelta(days=offset))
            remaining = re.sub(pattern, " ", remaining)
    for i, word in enumerate(
        ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    ):
        if match(word, text):
            dates.add(today + timedelta(days=(i - today.weekday()) % 7))
    try:
        for iso in re.findall(r"(?<!\d)\d{4}-\d\d-\d\d(?!\d)", text):
            dates.add(date.fromisoformat(iso))
        for d, m, y in re.findall(r"(?<![\d-])(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?!\d)", text):
            candidate = date(int(y) if y else today.year, int(m), int(d))
            if not y and candidate < today and today.month == 12 and candidate.month == 1:
                candidate = candidate.replace(year=today.year + 1)
            dates.add(candidate)
    except ValueError:
        return Choice(None, None, True)
    slots = [
        k
        for k, p in zip(
            SLOTS,
            (
                r"morning|subah|subha|savere|सुबह|सवेरे|காலை|kaalai|kalai",
                r"afternoon|noon|dopahar|dopaher|dopehar|dupehar|दोपहर|மதியம்|madhiyam|mathiyam",
                r"evening|shaam|sham|शाम|மாலை|maalai|malai",
            ),
        )
        if match(p, text)
    ]
    if (
        len(dates) > 1
        or len(slots) > 1
        or any(not valid_day(d, today) for d in dates)
        or match(r"yesterday|next week|night|midnight|रात|இரவு|raat|sunday|रविवार|ஞாயிறு", text)
    ):
        return Choice(None, None, True)
    return Choice(next(iter(dates)).isoformat() if dates else None, slots[0] if slots else None)


# Each row follows LANG order. Hindi and Tamil output are romanised for the pilot.
COPY = {
    "CUSTOMER_NOT_REACHABLE": (
        "We missed you. When can we try again?",
        "Aapse sampark nahin hua. Dobara kab aayein?",
        "Aapse contact nahi hua. Delivery dobara kab karein?",
        "Ungalai thodarbu kolla mudiyavillai. Meendum eppodhu varalaam?",
    ),
    "FUTURE_DELIVERY_REQUESTED": (
        "You asked for a later delivery. Which day and slot suit you?",
        "Aapne baad mein mangaya tha. Kis din aur kis samay aayein?",
        "Aapne later delivery maangi thi. Kaunsa din aur slot theek hai?",
        "Pinnar vara sonneergal. Endha naal, endha neram vasadhi?",
    ),
    "ADDRESS_ISSUE": (
        "We couldn't find the address. Which detail needs correcting?",
        "Pata nahin mila. Kya sudharna hai?",
        "Address nahi mila. Kaunsi detail change karni hai?",
        "Mugavari kidaikkavillai. Enna maatra vendum?",
    ),
    "COD_NOT_READY": (
        "Cash wasn't ready. Would another delivery time help?",
        "Nagad taiyaar nahin tha. Kya doosre samay aayein?",
        "Cash ready nahi tha. Delivery ka time badlein?",
        "Panam thayaaraga illai. Veru nerathil varalaama?",
    ),
    "CUSTOMER_REFUSED": (
        "Delivery was declined. Would you still like this order?",
        "Aapne lene se mana kiya tha. Kya ab bhi yeh chahiye?",
        "Delivery decline hui thi. Kya ab bhi order chahiye?",
        "Delivery marukkappattadhu. Indha order innum vendumaa?",
    ),
    "unrecognised": (
        "Do you recognise this order? Could it be for someone at home?",
        "Kya yeh aapka ya ghar mein kisi ka order hai?",
        "Ye order aapka ya family mein kisi ka hai?",
        "Indha order ungalukkaa alladhu veettil yaarukkaavadhu?",
    ),
    "stop": (
        "Reply STOP to opt out.",
        "Sandesh rokne ke liye STOP likhein.",
        "Messages band karne ke liye STOP likhein.",
        "Seydhigalai niruththa STOP anuppavum.",
    ),
    "confirm": (
        "Book {when}? Reply yes to confirm.",
        "{when} par aayein? Pushti ke liye haan likhein.",
        "{when} ka slot book karein? Haan likhein.",
        "{when} padhivu seiyyalaama? Aam ena badhil anuppavum.",
    ),
    "scheduled": (
        "Your next delivery attempt is booked for {when}.",
        "Agla prayas {when} ke liye tay hai.",
        "Delivery {when} ke liye book ho gayi hai.",
        "Adutha muyarchi {when} padhivu seiyyappattadhu.",
    ),
    "ask": (
        "Which day and slot work for you? Choose morning, afternoon or evening.",
        "Kaunsa din aur samay? Subah, dopahar ya shaam?",
        "Kaunsa din aur slot? Subah, dopahar ya shaam?",
        "Endha naal? Kaalai, madhiyam alladhu maalai?",
    ),
    "day": (
        "Which day should we try?",
        "Kis din aayein?",
        "Kaunsa din theek hai?",
        "Endha naal varalaam?",
    ),
    "slot": (
        "Morning, afternoon or evening?",
        "Subah, dopahar ya shaam?",
        "Subah, dopahar ya shaam?",
        "Kaalai, madhiyam alladhu maalai?",
    ),
    "invalid": (
        "Please choose one available day and slot. No Sunday deliveries.",
        "Kripya ek din aur samay chunein. Ravivaar ko seva band hai.",
        "Ek valid din aur slot chunein. Sunday delivery nahi hoti.",
        "Oru naalum neramum thervu seiyavum. Nyayiru sevai illai.",
    ),
    "review": (
        "The delivery desk needs to approve {when}. It isn't booked yet.",
        "{when} ke liye team ki manzoori baaki hai.",
        "{when} abhi desk approval ke liye pending hai.",
        "{when} nerathukku oppudhal kaathirukkiradhu.",
    ),
    "ops": (
        "I couldn't confirm the change. The delivery desk will review this.",
        "Badlaav ki pushti nahin hui. Hamari team jaanch karegi.",
        "Change confirm nahi hua. Delivery team check karegi.",
        "Maatram urudhiyaagavillai. Engal kuzhu saripaarppargal.",
    ),
    "handoff": (
        "I'll leave this with the delivery desk. Thank you.",
        "Hamari team is par dhyaan degi. Dhanyavaad.",
        "Delivery team isse dekhegi. Shukriya.",
        "Engal kuzhu idhai gavanikkum. Nandri.",
    ),
    "landmark": (
        "That sounds like a landmark. The desk can help with the address.",
        "Yeh pahchaan ki jagah lagti hai. Team pata dekhegi.",
        "Yeh landmark lagta hai. Team address check karegi.",
        "Idhu oru adaiyaalam. Kuzhu mugavariyai saripaarppargal.",
    ),
    "limited": (
        "I can help change the delivery time. Which day and slot work?",
        "Main samay badalne mein madad kar sakta hoon. Kab aayein?",
        "Delivery time change kar sakte hain. Kab aayein?",
        "Nerathai maatra udhavalaam. Eppodhu varalaam?",
    ),
}
SLOT_NAMES = dict(
    zip(
        SLOTS,
        (
            ("morning", "subah", "subah", "kaalai"),
            ("afternoon", "dopahar", "dopahar", "madhiyam"),
            ("evening", "shaam", "shaam", "maalai"),
        ),
    )
)


def opener(case):
    lead = f"Dellivery · {case.brand} · AWB …{case.suffix}"
    if case.language not in LANG:
        return f"{lead}\n{COPY[case.reason][0]} / {COPY[case.reason][1]}\nSTOP to opt out / Sandesh rokne ke liye STOP."
    lang = LANG.index(case.language)
    return f"{lead}\n{COPY[case.reason][lang]}\n{COPY['stop'][lang]}"


def reply(case, key, today):
    idx = LANG.index(case.language) if case.language in LANG else 0
    when = f"{case.day} · {SLOT_NAMES[case.slot][idx]} IST" if case.day and case.slot else ""
    msg = COPY[key][idx].format(when=when)
    if key in {"invalid", "day", "ask"}:
        msg += "\n" + " / ".join(d.isoformat() for d in options(today)) + " (IST)"
    return msg
