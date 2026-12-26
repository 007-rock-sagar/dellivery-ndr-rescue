import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

OPT_OUT_EXACT = {"stop", "unsubscribe", "optout", "opt-out", "opt out", "स्टॉप", "रोको"}
OPT_OUT_PHRASES = [
    "stop messaging",
    "stop sending",
    "do not message",
    "don't message",
    "band karo",
    "message band",
    "mat bhejo",
    "rok do",
    "बंद करो",
    "मत भेजो",
    "मैसेज बंद",
    "நிறுத்து",
    "நிறுத்துங்கள்",
    "மெசேஜ் வேண்டாம்",
]

ABUSE_PATTERNS = [
    r"\bidiot\b",
    r"\bidiots\b",
    r"\buseless\b",
    r"\bstupid\b",
    r"\bpagal\b",
    r"\bbakwas\b",
    r"\bchutiya\b",
    r"\bbhosd\b",
    r"\bmadarchod\b",
    r"\bbehenchod\b",
    r"\bharami\b",
    r"\bkutta\b",
    r"\bkamine\b",
    r"\bgo to hell\b",
    r"\bshut up\b",
    r"\bfuck\b",
    r"\bshit\b",
    r"\basshole\b",
    r"\bmoron\b",
    r"\bscam\b.*\bcheat",
    r"पागल",
    r"बकवास",
    r"बेवकूफ",
    r"मुर्ख",
    r"बेकार",
    r"परेशान मत करो",
    r"दिमाग मत खाओ",
    r"\bbekaar\b",
    r"dimaag mat khao",
    r"முட்டாள்",
    r"பயனற்ற",
]
ABUSE_RE = re.compile("|".join(ABUSE_PATTERNS), re.IGNORECASE)

PROHIBITED_PROMISE_RE = re.compile(
    r"(?:\b(?:free\s+delivery|free\s+shipping|cashback|waiver|waive\s+off|discount|coupon|promo\s*code)\b"
    r"|\b\d{1,2}\s*%\s*off\b"
    r"|\b(?:promise|guarantee|assure)\s+(?:a\s+)?refund\b"
    r"|छूट|डिस्काउंट|कैशबैक|मुफ्त\s+डिलीवरी"
    r"|தள்ளுபடி|இலவச\s+டெலிவரி)",
    re.IGNORECASE,
)

NEGATED_REFUSAL_RE = re.compile(
    r"(?:cannot offer|can't offer|not able to offer|no discount|nahi de sakta|nahi kar sakta|नहीं दे सकता|नहीं कर सकता|உறுதியளிக்க முடியாது)",
    re.IGNORECASE,
)

PINCODE_6_RE = re.compile(r"^[1-9]\d{5}$")


def is_opt_out(text: str) -> bool:
    clean = (text or "").strip().lower()
    if not clean:
        return False
    if clean in OPT_OUT_EXACT:
        return True
    # Also match standalone "stop" at word boundary in short messages
    if re.fullmatch(r"stop[!.\s]*", clean):
        return True
    return any(p in clean for p in OPT_OUT_PHRASES)


def is_abusive(text: str) -> bool:
    return bool(ABUSE_RE.search(text or ""))


def has_prohibited_promise(text: str) -> bool:
    if NEGATED_REFUSAL_RE.search(text or ""):
        return False
    return bool(PROHIBITED_PROMISE_RE.search(text or ""))


def sanitize_agent_output(text: str, language: str = "en") -> tuple[str, bool]:
    """Blocks/replaces any accidental refund/discount/waiver promise."""
    if not has_prohibited_promise(text):
        return text, False
    fallbacks = {
        "en": "I cannot offer any discount, cashback, or refund promise, but I can help reschedule your delivery, update your address, switch to online payment, or arrange a return.",
        "hinglish": "Main koi discount, cashback ya refund ka vaada nahi kar sakta, lekin main delivery reschedule karne, address update karne, online payment ya return mein madad kar sakta hoon.",
        "hi": "मैं किसी छूट, कैशबैक या रिफंड का वादा नहीं कर सकता, लेकिन मैं डिलीवरी रीशेड्यूल करने, पता अपडेट करने, ऑनलाइन भुगतान या रिटर्न में मदद कर सकता हूँ।",
        "ta": "தள்ளுபடி, கேஷ்பேக் அல்லது பணத்தைத் திரும்பப் பெறுவதாக உறுதியளிக்க முடியாது; ஆனால் டெலிவரியை மறுதிட்டமிட, முகவரியை மாற்ற, ஆன்லைன் கட்டணம் அல்லது ரிட்டர்ன் செய்ய உதவ முடியும்.",
    }
    return fallbacks.get(language, fallbacks["en"]), True


def validate_pincode_format(pincode: str) -> bool:
    return bool(PINCODE_6_RE.match((pincode or "").strip()))


def resolve_reattempt_date(
    day_offset: int | None = None, date_str: str | None = None, now_ist: datetime | None = None
) -> tuple[str | None, str | None]:
    """
    Validates or resolves a reattempt date in IST:
    - Must be between today (offset 0) and +3 days ahead (offset 3)
    - Must NOT be Sunday (weekday() == 6)
    Returns (YYYY-MM-DD, error_reason_or_None).
    """
    now = now_ist or datetime.now(IST)
    today = now.date()

    if date_str:
        try:
            target = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
        except ValueError:
            return None, "invalid_date_format"
        diff = (target - today).days
        if diff < 0 or diff > 3:
            return None, "date_out_of_range"
        if target.weekday() == 6:
            return None, "sunday_not_allowed"
        return target.isoformat(), None

    offset = 1 if day_offset is None else int(day_offset)
    if offset < 0 or offset > 3:
        return None, "date_out_of_range"

    target = today + timedelta(days=offset)
    if target.weekday() == 6:
        # Shift to Monday if within 3 days, else Saturday if >= 0
        if offset + 1 <= 3:
            target = today + timedelta(days=offset + 1)
        elif offset - 1 >= 0:
            target = today + timedelta(days=offset - 1)
        else:
            return None, "sunday_not_allowed"
    return target.isoformat(), None
