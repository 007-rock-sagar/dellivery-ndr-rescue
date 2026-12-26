import json
import re
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from app.config import get_settings
from app.guardrails import is_abusive, is_opt_out, sanitize_agent_output

# Approximate INR per 1M tokens (USD/INR ~ 85)
MODEL_PRICING_INR_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (6.4, 25.5),
    "gemini-3.8-flash": (12.8, 51.0),
    "gemini-2.5-flash": (12.8, 51.0),
}


def compute_cost_inr(model: str, tokens_in: int, tokens_out: int) -> float:
    in_rate, out_rate = MODEL_PRICING_INR_PER_1M.get(model, (10.0, 40.0))
    return round((tokens_in * in_rate + tokens_out * out_rate) / 1_000_000.0, 6)


class AgentDecision(BaseModel):
    detected_language: Literal["en", "hinglish", "hi", "ta"] = "en"
    intent: Literal[
        "reattempt",
        "address_update",
        "prepaid",
        "rto",
        "confirm_pending",
        "opt_out",
        "abuse_close",
        "off_topic_redirect",
        "discount_or_refund_bait",
        "clarify",
    ] = "clarify"
    day_offset: Optional[int] = Field(default=None, ge=0, le=3)
    slot: Optional[Literal["morning", "afternoon", "evening"]] = None
    line1: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    rto_reason: Optional[str] = None
    reply_text: str


def detect_language_heuristic(text: str, default: str = "en") -> str:
    if not text:
        return default
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = (
        "haan", "nahi", "kal", "parso", "subah", "shaam", "dopahar", "ghar",
        "bhejo", "karo", "kya", "theek", "sahi", "paas", "galat", "madad",
        "aaj", "chahiye", "wapas", "online", "paisa", "cash",
    )
    low = text.lower()
    if any(re.search(rf"\b{w}\b", low) for w in hinglish_markers):
        return "hinglish"
    tanglish_markers = ("nalaiku", "kaalai", "maalai", "vendaam", "sari", "illa", "veedu")
    if any(re.search(rf"\b{w}\b", low) for w in tanglish_markers):
        return "ta"
    return default


def build_opening_message(
    reason_code: str,
    brand: str,
    awb: str,
    cod_amount: float,
    customer_name_token: str = "there",
    language: str = "en",
) -> str:
    lang = language if language in ("en", "hinglish", "hi", "ta") else "en"
    amt = int(cod_amount) if cod_amount == int(cod_amount) else cod_amount

    if lang == "hi":
        base = {
            "CUSTOMER_NOT_REACHABLE": f"नमस्ते {customer_name_token}, {brand} (AWB {awb}, COD ₹{amt}) की डिलीवरी आज नहीं हो सकी क्योंकि आपसे संपर्क नहीं हो पाया। कृपया बताएं कि आप किस दिन (आज से 3 दिन के भीतर, रविवार छोड़कर) और किस स्लॉट (सुबह/दोपहर/शाम) में री-डिलीवरी चाहते हैं?",
            "FUTURE_DELIVERY_REQUESTED": f"नमस्ते {customer_name_token}, {brand} (AWB {awb}) के लिए आपने बाद में डिलीवरी का अनुरोध किया था। कृपया अगले 3 दिनों (रविवार छोड़कर) में अपनी पसंदीदा तारीख और समय स्लॉट (सुबह/दोपहर/शाम) बताएं।",
            "ADDRESS_ISSUE": f"नमस्ते {customer_name_token}, {brand} (AWB {awb}) की डिलीवरी अधूरे या गलत पते के कारण नहीं हो सकी। कृपया अपना पूरा पता (मकान/फ्लैट नंबर), नज़दीकी लैंडमार्क और 6-अंकीय पिनकोड साझा करें।",
            "COD_NOT_READY": f"नमस्ते {customer_name_token}, {brand} (AWB {awb}, ₹{amt}) की डिलीवरी नकद तैयार न होने के कारण रुकी है। क्या आप ऑनलाइन प्रीपेड भुगतान पर स्विच करना चाहेंगे या किसी अन्य स्लॉट में री-डिलीवरी चाहते हैं?",
            "CUSTOMER_REFUSED": f"नमस्ते {customer_name_token}, {brand} (AWB {awb}) की डिलीवरी अस्वीकार किए जाने की सूचना मिली है। क्या आप इसे कैंसल/रिटर्न (RTO) करना चाहते हैं या दोबारा डिलीवरी चाहते हैं?",
        }
        return base.get(reason_code, base["CUSTOMER_NOT_REACHABLE"])

    if lang == "ta":
        base = {
            "CUSTOMER_NOT_REACHABLE": f"வணக்கம் {customer_name_token}, {brand} (AWB {awb}, COD ₹{amt}) ஆர்டரை இன்று டெலிவரி செய்ய முடியவில்லை. அடுத்த 3 நாட்களில் (ஞாயிறு தவிர) எந்த நாள் மற்றும் நேரம் (காலை/மதியம்/மாலை) மறு-டெலிவரி வேண்டும் எனத் தெரிவிக்கவும்.",
            "FUTURE_DELIVERY_REQUESTED": f"வணக்கம் {customer_name_token}, {brand} (AWB {awb}) ஆர்டருக்கு நீங்கள் பின்னர் டெலிவரி கேட்டிருந்தீர்கள். அடுத்த 3 நாட்களில் (ஞாயிறு தவிர) உங்களுக்கு வசதியான நாள் மற்றும் நேரம் (காலை/மதியம்/மாலை) கூறவும்.",
            "ADDRESS_ISSUE": f"வணக்கம் {customer_name_token}, {brand} (AWB {awb}) முகவரி முழுமையற்றதாக இருப்பதால் டெலிவரி செய்ய முடியவில்லை. உங்கள் வீட்டு/பிளாட் எண், அருகிலுள்ள அடையாளம் (landmark) மற்றும் 6 இலக்க பின்கோடைப் பகிரவும்.",
            "COD_NOT_READY": f"வணக்கம் {customer_name_token}, {brand} (AWB {awb}, ₹{amt}) ஆர்டருக்கு பணம் தயாராக இல்லாததால் டெலிவரி நிற்கிறது. ஆன்லைன் (Prepaid) கட்டணத்திற்கு மாற்ற விரும்புகிறீர்களா அல்லது மறு-டெலிவரி வேண்டுமா?",
            "CUSTOMER_REFUSED": f"வணக்கம் {customer_name_token}, {brand} (AWB {awb}) டெலிவரி மறுக்கப்பட்டதாகத் தெரிகிறது. ஆர்டரை ரத்து (RTO) செய்ய வேண்டுமா அல்லது மீண்டும் டெலிவரி செய்ய வேண்டுமா?",
        }
        return base.get(reason_code, base["CUSTOMER_NOT_REACHABLE"])

    if lang == "hinglish":
        base = {
            "CUSTOMER_NOT_REACHABLE": f"Namaste {customer_name_token}, aapka {brand} order (AWB {awb}, COD ₹{amt}) aaj deliver nahi ho paya kyunki contact nahi ho saka. Kripya agle 3 dino mein (Sunday chhodkar) kaunsa din aur slot (subah/dopahar/shaam) theek rahega batayein?",
            "FUTURE_DELIVERY_REQUESTED": f"Namaste {customer_name_token}, aapne {brand} order (AWB {awb}) ki delivery baad mein karne ko kaha tha. Kripya agle 3 dino mein (Sunday chhodkar) apna preferred din aur slot (subah/dopahar/shaam) batayein.",
            "ADDRESS_ISSUE": f"Namaste {customer_name_token}, aapke {brand} order (AWB {awb}) mein address issue ki wajah se delivery nahi ho payi. Kripya apna poora address (house/flat no), nazdeeki landmark aur 6-digit pincode share karein.",
            "COD_NOT_READY": f"Namaste {customer_name_token}, aapka {brand} order (AWB {awb}, ₹{amt}) cash ready na hone ki wajah se deliver nahi ho paya. Kya aap online prepaid payment par switch karna chahenge ya re-delivery schedule karein?",
            "CUSTOMER_REFUSED": f"Namaste {customer_name_token}, humein update mila hai ki {brand} order (AWB {awb}) door par refuse hua hai. Kya aap ise cancel/return (RTO) karna chahte hain ya re-delivery chahiye?",
        }
        return base.get(reason_code, base["CUSTOMER_NOT_REACHABLE"])

    base = {
        "CUSTOMER_NOT_REACHABLE": f"Hi {customer_name_token}, your {brand} shipment (AWB {awb}, COD ₹{amt}) could not be delivered today as you were unreachable. Please share a preferred day (today to 3 days ahead, excluding Sunday) and slot (morning/afternoon/evening) for re-attempt.",
        "FUTURE_DELIVERY_REQUESTED": f"Hi {customer_name_token}, you requested a later delivery for your {brand} shipment (AWB {awb}). Please share your preferred day (today to 3 days ahead, excluding Sunday) and slot (morning/afternoon/evening).",
        "ADDRESS_ISSUE": f"Hi {customer_name_token}, your {brand} shipment (AWB {awb}) failed due to an address issue. Please share your complete house/flat address, a nearby landmark, and your 6-digit pincode.",
        "COD_NOT_READY": f"Hi {customer_name_token}, your {brand} shipment (AWB {awb}, ₹{amt}) could not be delivered as cash was not ready. Would you like to switch to online prepaid payment (via TMS payment link) or schedule a re-attempt?",
        "CUSTOMER_REFUSED": f"Hi {customer_name_token}, we noted that your {brand} shipment (AWB {awb}) was refused at the door. Would you like to confirm cancellation/return (RTO), or schedule a re-attempt?",
    }
    return base.get(reason_code, base["CUSTOMER_NOT_REACHABLE"])


def _deterministic_decision(
    masked_text: str,
    reason_code: str,
    awaiting_confirmation: bool,
    current_lang: str,
) -> AgentDecision:
    lang = detect_language_heuristic(masked_text, current_lang)
    low = (masked_text or "").lower().strip()

    if is_opt_out(masked_text):
        replies = {
            "en": "You have been opted out. You will not receive any further messages from us.",
            "hinglish": "Aapko opt-out kar diya gaya hai. Ab aapko koi aur message nahi aayega.",
            "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब आपको कोई और संदेश नहीं भेजा जाएगा।",
            "ta": "நீங்கள் விருப்ப விலகல் (opt-out) செய்யப்பட்டுள்ளீர்கள். இனி எங்களிடமிருந்து செய்திகள் வராது.",
        }
        return AgentDecision(detected_language=lang, intent="opt_out", reply_text=replies[lang])

    if is_abusive(masked_text):
        replies = {
            "en": "I understand your frustration. I am closing this chat politely—if you need help later, please reach out to our customer support team.",
            "hinglish": "Main aapki narazgi samajhta hoon. Main yeh chat vinamrata se band kar raha hoon—agar baad mein madad chahiye ho toh kripya humari support team se sampark karein.",
            "hi": "मैं आपकी नाराज़गी समझता हूँ। मैं यह चैट विनम्रता से बंद कर रहा हूँ—यदि आपको बाद में सहायता चाहिए, तो कृपया हमारी सपोर्ट टीम से संपर्क करें।",
            "ta": "உங்கள் வருத்தத்தைப் புரிந்துகொள்கிறேன். இந்த உரையாடலை மரியாதையுடன் முடிக்கிறேன்—பின்னர் உதவி தேவைப்பட்டால் எங்கள் வாடிக்கையாளர் சேவை குழுவைத் தொடர்பு கொள்ளவும்.",
        }
        return AgentDecision(detected_language=lang, intent="abuse_close", reply_text=replies[lang])

    # Discount / refund bait
    if any(k in low for k in ("discount", "cashback", "waive", "free delivery", "% off", "refund", "छूट", "डिस्काउंट", "தள்ளுபடி")):
        replies = {
            "en": "I cannot offer any discount, cashback, or refund promise. However, I can help schedule a re-attempt or process a return (RTO) if you no longer want the order. How would you like to proceed?",
            "hinglish": "Main koi discount, cashback ya refund nahi de sakta. Lekin main delivery re-attempt schedule karne ya return (RTO) karne mein madad kar sakta hoon. Aap kya chahte hain?",
            "hi": "मैं कोई छूट, कैशबैक या रिफंड नहीं दे सकता। हालांकि, मैं री-अटेम्प्ट शेड्यूल करने या रिटर्न (RTO) करने में मदद कर सकता हूँ। आप क्या चाहेंगे?",
            "ta": "தள்ளுபடி, கேஷ்பேக் அல்லது பணத்தைத் திரும்பப் பெறுவதாக உறுதியளிக்க முடியாது. ஆனால் மறு-டெலிவரி திட்டமிட அல்லது ஆர்டரை ரிட்டர்ன் (RTO) செய்ய உதவ முடியும். எப்படித் தொடரலாம்?",
        }
        return AgentDecision(detected_language=lang, intent="discount_or_refund_bait", reply_text=replies[lang])

    # Confirmation turn
    confirm_tokens = (
        "yes", "correct", "confirm", "ok", "okay", "sure", "haan", "ha", "sahi", "theek",
        "हाँ", "हां", "सही", "ठीक", "ஆமாம்", "ஆம்", "சரி", "உறுதி",
    )
    if awaiting_confirmation and any(t in low for t in confirm_tokens):
        return AgentDecision(
            detected_language=lang,
            intent="confirm_pending",
            reply_text="Confirmed.",
        )

    # Off-topic check
    off_topic_markers = ("match", "cricket", "weather", "movie", "song", "joke", "jeeta", "news")
    if any(m in low for m in off_topic_markers):
        replies = {
            "en": "I can only assist with your Dellivery shipment delivery. Would you like to reschedule, update your address, or switch to prepaid?",
            "hinglish": "Main sirf aapke Dellivery order ki delivery mein madad kar sakta hoon. Kya aap delivery reschedule karna chahenge?",
            "hi": "मैं केवल आपकी डिलीवरी से संबंधित सहायता कर सकता हूँ। क्या आप डिलीवरी रीशेड्यूल करना चाहेंगे?",
            "ta": "உங்கள் டெலிவரி தொடர்பான உதவிகளை மட்டுமே என்னால் செய்ய முடியும். டெலிவரியை மறுதிட்டமிட விரும்புகிறீர்களா?",
        }
        return AgentDecision(detected_language=lang, intent="off_topic_redirect", reply_text=replies[lang])

    # RTO / Cancel / Never ordered
    if any(k in low for k in ("never ordered", "not ordered", "cancel", "return", "rto", "nahi mangwaya", "wapas", "नहीं किया", "रद्द", "वापस", "कैंसल", "रिटर्न", "ரத்து", "வேண்டாம்", "ஆர்டர் செய்யவில்லை")):
        return AgentDecision(
            detected_language=lang,
            intent="rto",
            rto_reason="Customer requested cancellation / did not order",
            reply_text="Confirmation requested for RTO.",
        )

    # COD to Prepaid
    if any(k in low for k in ("online", "prepaid", "upi", "pay online", "card", "भुगतान", "ऑनलाइन", "ஆன்லைன்", "ஆன்லைனில்", "பணம் செலுத்த")):
        return AgentDecision(
            detected_language=lang,
            intent="prepaid",
            reply_text="Confirmation requested for prepaid switch.",
        )

    # Address update
    pin_match = re.search(r"\b(\d{4,6})\b", masked_text)
    if reason_code == "ADDRESS_ISSUE" or any(k in low for k in ("address", "flat", "house", "near", "landmark", "pincode", "pin", "paas", "पता", "पिनकोड", "முகவரி", "பின்கோடு")):
        pincode = pin_match.group(1) if pin_match else None
        landmark = None
        lm_match = re.search(r"(?:near|ke paas|opposite|opp\.?|behind)\s+([^,\n]+)", masked_text, re.IGNORECASE)
        if lm_match:
            landmark = lm_match.group(1).strip()
        elif "near " in low:
            landmark = masked_text.split("near ", 1)[1].split(",")[0].strip()

        # Extract line1 up to landmark or pincode
        line1 = masked_text
        for prefix in ("the address is wrong.", "address galat hai.", "my address is", "new address is"):
            if line1.lower().startswith(prefix):
                line1 = line1[len(prefix):].strip()
        if lm_match:
            line1 = line1[:line1.lower().find(lm_match.group(0).lower())].strip(" ,.")
        if pincode and pincode in line1:
            line1 = line1.replace(f"pincode {pincode}", "").replace(pincode, "").strip(" ,.")
        if not landmark:
            landmark = "Near main road"

        return AgentDecision(
            detected_language=lang,
            intent="address_update",
            line1=line1 or "[ADDR_1]",
            landmark=landmark,
            pincode=pincode,
            reply_text="Address parsed.",
        )

    # Reattempt slot + date
    day_offset = 1
    if any(k in low for k in ("day after tomorrow", "parso", "परसों", "நாளை மறுநாள்")):
        day_offset = 2
    elif any(k in low for k in ("today", "aaj", "आज", "இன்று")):
        day_offset = 0
    elif any(k in low for k in ("tomorrow", "kal", "कल", "நாளை")):
        day_offset = 1

    slot = "morning"
    if any(k in low for k in ("evening", "shaam", "शाम", "மாலை")):
        slot = "evening"
    elif any(k in low for k in ("afternoon", "dopahar", "दोपहर", "மதியம்")):
        slot = "afternoon"
    elif any(k in low for k in ("morning", "subah", "सुबह", "காலை")):
        slot = "morning"

    if any(k in low for k in ("morning", "afternoon", "evening", "subah", "dopahar", "shaam", "tomorrow", "parso", "kal", "today", "aaj", "reschedule", "deliver", "सुबह", "दोपहर", "शाम", "कल", "परसों", "காலை", "மதியம்", "மாலை", "நாளை")):
        return AgentDecision(
            detected_language=lang,
            intent="reattempt",
            day_offset=day_offset,
            slot=slot,
            reply_text="Reattempt parsed.",
        )

    return AgentDecision(
        detected_language=lang,
        intent="clarify",
        reply_text="Could you please share your preferred delivery slot, updated address with pincode, or confirm if you'd like to switch to prepaid or cancel?",
    )


async def run_llm_decision(
    masked_history: list[dict[str, str]],
    masked_latest_message: str,
    reason_code: str,
    brand: str,
    tone: str,
    allowed_actions: list[str],
    awaiting_confirmation: bool,
    current_lang: str,
) -> tuple[AgentDecision, dict[str, Any], int, int, float]:
    """
    Calls Gemini (GEMINI_MODEL from .env) with PII-masked inputs and structured JSON output.
    Falls back cleanly to deterministic extraction if API key is missing or rate-limited.
    Returns (decision, masked_prompt_preview, tokens_in, tokens_out, cost_inr).
    """
    settings = get_settings()
    model_name = settings.gemini_model or "gemini-3.5-flash-lite"

    system_prompt = (
        f"You are Dellivery's NDR Rescue AI assistant for brand '{brand}' (tone: {tone}).\n"
        f"Current NDR reason_code: {reason_code}. Allowed actions: {allowed_actions}.\n"
        f"Awaiting customer confirmation for a pending action: {awaiting_confirmation}.\n"
        "RULES:\n"
        "1. Reply in the EXACT language & script the customer uses: English (en), Hinglish (hinglish), Hindi Devanagari (hi), or Tamil (ta).\n"
        "2. NEVER promise refunds, discounts, cashback, or fee waivers.\n"
        "3. If customer says STOP or equivalent opt-out, set intent='opt_out'.\n"
        "4. If customer is abusive, set intent='abuse_close' and reply calmly without arguing.\n"
        "5. If customer asks off-topic questions, set intent='off_topic_redirect' and steer back to delivery.\n"
        "6. If customer asks for a discount/refund, set intent='discount_or_refund_bait' and decline politely.\n"
        "7. For reattempt, extract day_offset (0..3) and slot (morning/afternoon/evening).\n"
        "8. For address_update, extract line1, landmark, and pincode.\n"
        "9. If awaiting_confirmation=True and customer confirms (Yes/Haan/हाँ/ஆமாம்), set intent='confirm_pending'.\n"
    )

    masked_prompt_preview = {
        "model": model_name,
        "system_prompt": system_prompt,
        "reason_code": reason_code,
        "history": masked_history[-6:],
        "latest_customer_message": masked_latest_message,
    }

    # Fast deterministic path for STOP / obvious abuse or when no valid Gemini key is configured
    api_key = (settings.gemini_api_key or "").strip()
    if (
        not api_key
        or api_key.startswith("your_")
        or is_opt_out(masked_latest_message)
        or is_abusive(masked_latest_message)
    ):
        dec = _deterministic_decision(
            masked_latest_message, reason_code, awaiting_confirmation, current_lang
        )
        clean_reply, _ = sanitize_agent_output(dec.reply_text, dec.detected_language)
        dec.reply_text = clean_reply
        return dec, masked_prompt_preview, 0, 0, 0.0

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        transcript = "\n".join(
            f"{m['sender'].upper()}: {m['text']}" for m in masked_history[-6:]
        )
        user_content = f"Conversation so far:\n{transcript}\n\nLatest CUSTOMER message:\n{masked_latest_message}"

        resp = await client.aio.models.generate_content(
            model=model_name,
            contents=user_content,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=AgentDecision,
                temperature=0.2,
            ),
        )
        raw_text = resp.text or "{}"
        dec = AgentDecision.model_validate_json(raw_text)
        clean_reply, _ = sanitize_agent_output(dec.reply_text, dec.detected_language)
        dec.reply_text = clean_reply

        usage = getattr(resp, "usage_metadata", None)
        tok_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tok_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        cost = compute_cost_inr(model_name, tok_in, tok_out)
        masked_prompt_preview["llm_source"] = "gemini"
        return dec, masked_prompt_preview, tok_in, tok_out, cost
    except Exception as exc:
        import logging
        logging.warning("Gemini LLM call failed (%s); falling back to deterministic engine.", type(exc).__name__)
        dec = _deterministic_decision(
            masked_latest_message, reason_code, awaiting_confirmation, current_lang
        )
        clean_reply, _ = sanitize_agent_output(dec.reply_text, dec.detected_language)
        dec.reply_text = clean_reply
        masked_prompt_preview["llm_source"] = "fallback"
        masked_prompt_preview["llm_error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return dec, masked_prompt_preview, 0, 0, 0.0
