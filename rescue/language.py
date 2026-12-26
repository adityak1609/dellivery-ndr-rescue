"""Deterministic slot extraction and reviewed copy. All customer-facing text comes from templates."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

from . import native

LANG = ("en", "hi", "hinglish", "ta")
SLOTS = ("morning", "afternoon", "evening")


def clean(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold().replace("’", "'")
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


def contact_exception(text):
    limited_contact = match(
        r"before|after|until|till|between|during|today|tonight|tomorrow|for now|right now|"
        r"at night|in the (?:morning|afternoon|evening)|weekends?|weekdays?|"
        r"only|instead|rather|temporarily|unless|if|just call|call me|"
        r"abhi|sirf|pehle|baad|tak|aaj|kal|अभी|सिर्फ|तक|बाद|மட்டும்|வரை",
        text,
    )
    return limited_contact or match(
        r"(?:don't|dont|do not|never) (?:stop|unsubscribe|remove|opt out)|"
        r"why|what|when|how|did you|have you|would happen|क्या|क्यों|ஏன்",
        text,
    )


def opt_out(text):
    """Recognise a stop command or withdrawal of messaging permission.

    A bare command must stand alone. For longer requests require a messaging
    object and distinguish temporary limits or a change of contact channel.
    """
    limited_contact = contact_exception(text)
    clauses = re.split(r"\s*[,;.!?।\n]+\s*", text)
    for clause in clauses:
        command = re.sub(r"^(?:(?:please|pls|kindly|kripya|कृपया|தயவுசெய்து) )+", "", clause)
        command = re.sub(r" (?:please|pls|now|thanks|thank you|ji)$", "", command)
        if re.fullmatch(
            r"stop|unsubscribe(?: me)?|opt[ -]?out|band kar(?:o| do)|rok do|bas karo|"
            r"बंद कर(?:ें|ो| दो)|रोक(?:ो| दें| दो)|நிறுத்து(?:ங்கள்|ங்க|வும்)?|"
            r"niruth(?:u|unga|ungal)|அனுப்பாதீர்கள்",
            command,
        ):
            return True
        if limited_contact:
            continue
        if match(
            r"leave me alone|remove my (?:number|phone number|contact)|"
            r"unsubscribe me|opt me out|stop (?:all |sending (?:me )?)?"
            r"(?:messaging|texting|contacting|messages?|msgs?|texts?|sms|notifications?)|"
            r"(?:do not|don't|dont|never) (?:text|contact|message|msg|send (?:me )?(?:any )?(?:messages?|texts?|sms))|"
            r"no more (?:messages|texts|sms)|"
            r"(?:message|msg|messages|sms|sampark) (?:mat (?:karo|karna|bhejo|bhejna)|band (?:karo|kar do))|"
            r"(?:संदेश|मैसेज) (?:मत भेजो|न भेजें|मत करो|मत करना|बंद)|"
            r"செய்தி வேண்டாம்|செய்திகளை நிறுத்தவும்|செய்தி அனுப்பாதீர்கள்|"
            r"message venam|msg venam|message anuppathinga",
            command,
        ):
            return True
    return False


def order_decision(text):
    """Separate keeping an order, denying recognition and explicitly declining delivery."""
    if match(
        r"(?:never|not|didn't|didnt|don't|dont) (?:say|said|tell|told|mean|meant|ask|claim|claimed)",
        text,
    ):
        return "keep"
    # Negation attaches to the action. "Don't want to cancel" protects the order.
    protects_order = match(
        r"(?:not|never|didn't|didnt|don't|dont|won't|no|stop) "
        r"(?:(?:want to|want a|please|the|to|(?:ask\w*|tell|told) (?:you )?to) )?"
        r"(?:refus\w*|declin\w*|cancel\w*|return\w*|reject\w*)|"
        r"(?:cancel|stop|reverse|undo) (?:my |this |the )?(?:return|cancellation|rto)|"
        r"(?:not|don't|dont|never) want .{1,40} (?:cancelled|canceled|returned|sent back|rejected)|"
        r"(?:cancel|return|wapas|mana|रद्द|वापस|मना) (?:mat|nahi+n?|नहीं|मत)|"
        r"(?:mat|nahi+n?|मत|नहीं) (?:cancel|return|wapas|रद्द|वापस)|"
        r"(?:ரத்து|திருப்பி)(?: செய்ய| அனுப்ப)? வேண்டாம்",
        text,
    )
    if protects_order:
        return "keep"
    # Only count a negative wish when the whole object is the shipment.
    # For example, rejecting a delay says nothing about wanting the order.
    decline = (
        r"(?:don't|dont|do not|no longer) want (?:the |my |this )?"
        r"(?:it|order|parcel|package|delivery|this)(?: anymore| any more| now)?(?=$|[,;.!?।])|"
        r"send (?:it|this|the order) back"
    )
    remaining, declines = re.subn(r"\b(?:" + decline + r")\b", " ", text)
    if match(
        r"(?:please |re-?)?deliver|redelivery|reschedule|reattempt|"
        r"(?:send|bring|keep|receive|accept|collect) (?:it|this|my|the|me)|"
        r"(?:i |we )?(?:still )?(?:want|need|would like) (?:my |the |this |that )?"
        r"(?:parcel|package|order|delivery|it|this|to receive|to keep)|"
        r"(?:mujhe|parcel|order|delivery|yeh?|मुझे|पार्सल|ऑर्डर) (?:bhi |abhi |भी )?"
        r"(?:chahiye|chaahiye|चाहिए)|bhej do|le lunga|भेज दो|"
        r"(?:பார்சல்|ஆர்டர்|எனக்கு) வேண்டும்|கொண்டு வாருங்கள்",
        remaining,
    ):
        return "keep"
    if declines or match(r"cancel|return|refuse|decline|reject|wapas|रद्द|वापस|ரத்து|திருப்பி", text):
        if match(
            r"if|whether|why|how|can i|could i|may i|maybe|policy|status|later|agar|kya|क्या", text
        ):
            return "unclear"
        if declines or match(
            r"^(?:please |kindly )?(?:cancel|return|reject|refuse|decline)$|"
            r"(?:cancel|return|reject|refuse|decline) (?:my|the|this|that|it|order|parcel|delivery|please|now|karo|kar do)|"
            r"(?:please|want to|want a|i) (?:cancel|return|reject|refuse|decline)|"
            r"wapas (?:le|bhej)|रद्द (?:करो|करें|कीजिए)|"
            r"वापस (?:ले|भेज)|ரத்து செய்யுங்கள்|திருப்பி அனுப்புங்கள்",
            text,
        ):
            return "decline"
        return "unclear"
    if match(r"nahi+n? chahiye|नहीं चाहिए|வேண்டாம்", text):
        return "decline"
    if match(
        r"not ordered|never ordered|did(?:n't| not) order|didnt order|order (?:hi )?nahi kiya|ऑर्डर नहीं किया|ஆர்டர் செய்யவில்லை",
        text,
    ):
        return "unrecognised"
    return None


def confirmed(text):
    # Closed grammar. A yes with a new date, an instruction or a condition is never consent.
    words = re.sub(r"[,!.।?]+", " ", text)
    return bool(
        re.fullmatch(
            r"(?:yes|y|yeah|yep|ok(?:ay)?|sure|correct|confirm(?:ed)?|please confirm|book it|"
            r"haan+|han+|ha+n?|ji haan|theek hai|sahi hai|हाँ|हां|जी|सही है|ठीक है|"
            r"ஆம்|ஆமாம்|சரி|seri|aam(?:a+m?)?|sari)"
            r"(?: (?:please|correct|confirm|(?:please )?book it|do it|go ahead|that's right|that works|ji|sahi hai|"
            r"theek hai|kar (?:do|dijiye|dijie)|सही है|ठीक है|कर (?:दो|दीजिए)|சரி|seri|sari))?",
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
    if match(
        "hinglish|kal|aaj|parso|parson|subah|shaam|dopahar|haan|nahi|chahiye|paas|galat|bhej|karo|karta|lunga|kyun|batao|wapas",
        text,
    ):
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
    correction: bool = False


WEEKDAYS = (
    r"mon(?:day)?|somv?aar|som[wv]ar|सोमवार|திங்கட்கிழமை|திங்கள்(?:கிழமை|க்கிழமை)?",
    r"tue(?:s(?:day)?)?|mangal[wv]a+r|मंगलवार|செவ்வாய்(?:கிழமை|க்கிழமை)?",
    r"wed(?:nesday)?|budh[wv]a+r|बुधवार|புதன்(?:கிழமை|க்கிழமை)?",
    r"thu(?:rs?(?:day)?)?|guru[wv]a+r|गुरुवार|बृहस्पतिवार|வியாழன்(?:கிழமை|க்கிழமை)?",
    r"fri(?:day)?|shukra[wv]a+r|शुक्रवार|வெள்ளி(?:கிழமை|க்கிழமை)?",
    r"sat(?:urday)?|shani[wv]a+r|शनिवार|சனி(?:கிழமை|க்கிழமை)?",
    r"sun(?:day)?|ravi[wv]a+r|रविवार|ஞாயிறு|ஞாயிற்றுக்கிழமை",
)
NEGATED_TIME = (
    r"not|no|can't|cant|cannot|won't|wont|don't|dont|doesn't|doesnt|isn't|isnt|"
    r"unavailable|busy|except|avoid|skip|unable|nahi+n?|mat|नहीं|मत|"
    r"வேண்டாம்|முடியாது|இல்லை|venam|vendam|mudiyathu"
)


def choice(text: str, today: date) -> Choice:
    # Interpret the scope of a rejection before combining the day and slot.
    # Never inherit the rejected part from an earlier recap.
    if not match(NEGATED_TIME, text):
        return _extract_time(text, today)
    positive = []
    exclusions = []
    for clause in re.split(r"[,;.!?।]+|\b(?:but|instead|lekin|magar)\b|लेकिन|ஆனால்", text):
        part = _extract_time(clause, today)
        if match(NEGATED_TIME, clause) and (part.day or part.slot or part.invalid):
            exclusions.append(part)
        else:
            positive.append(clause)
    result = _extract_time(" ".join(positive), today)
    if not exclusions:
        return result
    if result.invalid or not (result.day or result.slot):
        return Choice(None, None, True)
    for excluded in exclusions:
        if excluded.invalid:
            continue
        if (not excluded.day or excluded.day == result.day) and (
            not excluded.slot or excluded.slot == result.slot
        ):
            return Choice(None, None, True)
    return Choice(result.day, result.slot, correction=True)


def _extract_time(text: str, today: date) -> Choice:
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
    for i, word in enumerate(WEEKDAYS):
        if match(word, text):
            if match(r"(?:last|past|previous|पिछले|கடந்த) (?:" + word + ")", text):
                return Choice(None, None, True)
            offset = (i - today.weekday()) % 7
            if offset == 0 and match(r"(?:next|coming|agle|अगले|அடுத்த) (?:" + word + ")", text):
                offset = 7
            dates.add(today + timedelta(days=offset))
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
                r"evening|shaam|sham|शाम|மாலை|சாயங்காலம்|maalai|malai|saaya?ngaa?lam|after (?:5|6|7)(?::00)? ?pm",
            ),
        )
        if match(p, text)
    ]
    if (
        len(dates) > 1
        or len(slots) > 1
        or any(not valid_day(d, today) for d in dates)
        or match(r"yesterday|next week|last week|night|midnight|रात|இரவு|raat", text)
    ):
        return Choice(None, None, True)
    return Choice(next(iter(dates)).isoformat() if dates else None, slots[0] if slots else None)


# Each row follows LANG order. Hindi and Tamil output are romanised for the pilot.
COPY = {
    "closed": (
        "This case is closed.",
        "Yeh mamla band hai.",
        "Yeh case close hai.",
        "Indha padhivu mudindhadhu.",
    ),
    "change_failed": (
        "I couldn't verify the new slot. The delivery desk will check your booking.",
        "Naya samay tay nahin hua. Team jaanch karegi.",
        "Slot change confirm nahi hua. Desk check karega.",
        "Pudhiya neram uruthi aagavillai. Kuzhu saripaarkkum.",
    ),
    "cash_slot": (
        "Cash wasn't ready. Would another delivery time help?",
        "Nagad taiyaar nahin tha. Kya doosre samay aayein?",
        "Cash ready nahi tha. Delivery ka time badlein?",
        "Panam thayaaraga illai. Veru nerathil varalaama?",
    ),
    "staff_only": (
        "We couldn't deliver your order. Our delivery desk will review the issue.",
        "Delivery nahin ho paayi. Hamari team jaanch karegi.",
        "Delivery nahi ho paayi. Delivery team check karegi.",
        "Delivery seiyya mudiyavillai. Engal kuzhu saripaarkkum.",
    ),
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
        "We couldn't find the address. Please share the house number, landmark and PIN.",
        "Pata nahin mila. Ghar ka number, paas ki nishaani aur PIN bataayein.",
        "Address nahi mila. House number, landmark aur PIN batayein.",
        "Mugavari kidaikkavillai. Veettu enn, adaiyaalam, PIN sollunga.",
    ),
    "COD_NOT_READY": (
        "Cash wasn't ready. Would you like a payment link or another delivery time?",
        "Nagad taiyaar nahin tha. Bhugtaan ka link bhejein ya doosre samay aayein?",
        "Cash ready nahi tha. Payment link bhejein ya delivery ka time badlein?",
        "Panam thayaaraga illai. Panam selutha link vendumaa, veru nerathil varalaama?",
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
    "clarify_order": (
        "Do you still want the parcel? Your order hasn't changed. You can also ask for a person.",
        "Kya aapko parcel abhi bhi chahiye? Order mein badlav nahin hua. Aap team se baat kar sakte hain.",
        "Parcel abhi bhi chahiye? Order change nahi hua. Aap team se baat kar sakte hain.",
        "Parcel innum venduma? Order maaravillai. Engal kuzhuvidam pesalaam.",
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
    "open_slots": (
        "Which available slot works for you? {slots}",
        "Kaunsa samay theek rahega? {slots}",
        "Kaunsa slot theek hai? {slots}",
        "Endha neram vasadhi? {slots}",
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
    "confirm_address": (
        "Save this address?\n{address}\nReply yes to confirm.",
        "Yeh pata darj karein?\n{address}\nHaan likhein.",
        "Ye address save karein?\n{address}\nHaan likhein.",
        "Indha mugavariyai semikkalaama?\n{address}\nAam ena badhil anuppavum.",
    ),
    "details": (
        "Please send the house or flat number, street, a nearby landmark and six-digit PIN.",
        "Ghar ka number, gali, paas ki nishaani aur chhah ankon ka PIN bataayein.",
        "House number, street, landmark aur 6-digit PIN bhejein.",
        "Veettu enn, theru, arugil ulla adaiyaalam, aaru ilakka PIN sollunga.",
    ),
    "bad_pin": (
        "Please check the PIN and send a valid six-digit code.",
        "Kripya chhah ankon ka sahi PIN bhejein.",
        "Sahi 6-digit PIN bhejein.",
        "Sariyaana aaru ilakka PIN anuppunga.",
    ),
    "unsupported": (
        "We can't deliver to that PIN. Please check and send another PIN.",
        "Is PIN par seva uplabdh nahin hai. Doosra PIN bhejein.",
        "Is PIN par delivery nahi hoti. Doosra PIN bhejein.",
        "Indha PIN-il sevai illai. Veru PIN anuppunga.",
    ),
    "address_saved": (
        "Your address is updated. The desk still needs to arrange the next attempt.",
        "Pata badal diya hai. Agla samay team tay karegi.",
        "Address update ho gaya. Delivery slot abhi baaki hai.",
        "Mugavari maatrappattadhu. Adutha nerathai kuzhu mudivu seiyum.",
    ),
    "confirm_payment": (
        "Switch from cash and ask Dellivery to send a payment link? Reply yes to confirm.",
        "Nagad ki jagah bhugtaan ka link bhejein? Haan likhein.",
        "Cash ki jagah online payment link bhejein? Haan likhein.",
        "Panam selutha link anuppalaama? Aam ena badhil anuppavum.",
    ),
    "payment_pending": (
        "Dellivery sent a payment link. Payment is still pending.",
        "Bhugtaan ka link bhej diya hai. Bhugtaan abhi baaki hai.",
        "Payment link bhej diya hai. Payment abhi pending hai.",
        "Link anuppappattadhu. Panam innum varavillai.",
    ),
    "confirm_return": (
        "This will cancel delivery and return the order to the seller. Reply yes to confirm.",
        "Delivery radd ho jaayegi aur order vikreta ko vaapas jaayega. Pushti ke liye haan likhein.",
        "Delivery cancel ho jaayegi aur order seller ko return hoga. Confirm karne ke liye haan likhein.",
        "Delivery raththu aagum. Order virpanaiyaalarukku thiruppi anuppappadum. Urudhi seiyya aam ena badhil anuppavum.",
    ),
    "returned": (
        "The return request has been recorded. Thank you for letting us know.",
        "Vaapsi ka anurodh darj ho gaya hai. Dhanyavaad.",
        "Return request record ho gayi hai. Shukriya.",
        "Thiruppi anuppa korikkai padhivu seiyyappattadhu. Nandri.",
    ),
    "close_politely": (
        "I'll close this chat now. Our delivery desk is available if you need help.",
        "Yeh baatcheet yahin samaapt karte hain. Sahaayata ke liye team se sampark karein.",
        "Chat yahin close karte hain. Help ke liye delivery team se contact kar sakte hain.",
        "Inge uraiyaadalai mudikkiren. Udhavikku engal kuzhuvai anugalaam.",
    ),
    "no_promise": (
        "I can't offer that. Would you like another delivery attempt or a return?",
        "Yeh sambhav nahin hai. Dobara aayein ya order vaapas bhejein?",
        "Ye offer nahi kar sakte. Delivery dobara karein ya return?",
        "Adhu iyalaadhu. Meendum varalaama alladhu thiruppi anuppalaama?",
    ),
    "reminder": (
        "Would you still like help with your delivery? Reply STOP to opt out.",
        "Kya delivery mein madad chahiye? Sandesh rokne ke liye STOP likhein.",
        "Delivery mein help chahiye? Messages band karne ke liye STOP likhein.",
        "Delivery-kku udhavi thevaiyaa? Niruththa STOP anuppavum.",
    ),
    "desk_check": (
        "I've taken over your case. I'll check the delivery details before making any changes.",
        "Ab main aapka maamla dekh raha hoon. Pehle delivery ki jaankari jaanchunga.",
        "Ab main aapka case dekh raha hoon. Pehle delivery details check karunga.",
        "Ungal korikkaiyai naan paarkkiren. Mudhalil delivery vivarangalai saripaarkkiren.",
    ),
    "desk_slot": (
        "Which day and time would suit you? I'll check with dispatch before confirming.",
        "Kaunsa din aur samay theek hai? Pehle team se jaanch karunga.",
        "Kaunsa din aur slot chahiye? Pehle team se check karunga.",
        "Endha naal, endha neram vasadhi? Mudhalil kuzhuvidam ketkiren.",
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


def opener(case, brand=None):
    lead = f"Dellivery · {case.brand} · AWB …{case.suffix}"
    reason = case.reason
    if brand:
        if reason == "COD_NOT_READY" and "payment-mode" not in brand.actions:
            reason = "cash_slot"
        if brand_handoff(reason, brand.actions):
            reason = "staff_only"
        if brand.tone == "warm":
            salutation = {
                "hi": "Namaste",
                "ta": "Vanakkam",
                "en": "Hello",
                "hinglish": "Namaste",
                "unknown": "Hi / Namaste",
            }
            lead = salutation[case.language] + "! " + lead
    if case.language not in LANG:
        return f"{lead}\n{COPY[reason][0]} / {COPY[reason][1]}\nSTOP to opt out / Sandesh rokne ke liye STOP."
    lang = LANG.index(case.language)
    return f"{lead}\n{COPY[reason][lang]}\n{COPY['stop'][lang]}"


def brand_handoff(reason, actions):
    required = {
        "ADDRESS_ISSUE": {"address"},
        "COD_NOT_READY": {"payment-mode", "reattempt"},
        "CUSTOMER_REFUSED": {"rto", "reattempt"},
        "unrecognised": {"rto", "reattempt"},
    }
    return not required.get(reason, {"reattempt"}).intersection(actions)


def reply(case, key, today, address="", *, available_days=None, slots=SLOTS):
    idx = LANG.index(case.language) if case.language in LANG else 0
    names = tuple(SLOT_NAMES[s][idx] for s in SLOTS)
    use_native = getattr(case, "native_script", False) and case.language in native.SLOTS
    if use_native:
        names = native.SLOTS[case.language]
    when = f"{case.day} · {names[SLOTS.index(case.slot)]} IST" if case.day and case.slot else ""
    if key == "slot" and len(slots) < len(SLOTS):
        key = "open_slots"
    template = (
        native.COPY[key][int(case.language == "ta")]
        if use_native and key in native.COPY
        else COPY[key][idx]
    )
    msg = template.format(
        when=when, address=address, slots=" / ".join(names[SLOTS.index(s)] for s in slots)
    )
    if key in {"invalid", "day", "ask"}:
        days = options(today) if available_days is None else available_days
        msg += "\n" + " / ".join(d.isoformat() for d in days) + " (IST)"
    return msg
