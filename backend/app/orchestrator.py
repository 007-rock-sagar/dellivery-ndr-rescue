import json
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails import (
    resolve_reattempt_date,
    sanitize_agent_output,
    validate_pincode_format,
)
from app.llm_agent import build_opening_message, detect_language_heuristic, run_llm_decision
from app.models import BrandConfig, Conversation, Message, Shipment, TimelineEvent
from app.pii_masker import PiiMasker, decrypt_secret, encrypt_secret, hash_key
from app.pincode_service import check_pincode_serviceability
from app.tms_client import TmsClient


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _format_confirmation_prompt(action: str, payload: dict[str, Any], lang: str) -> str:
    if action == "reattempt":
        d, s = payload["date"], payload["slot"]
        msgs = {
            "en": f"Please confirm: re-attempt delivery on {d} ({s} slot)? Reply 'Yes, correct' to confirm.",
            "hinglish": f"Kripya confirm karein: delivery {d} ({s} slot) par schedule karein? Confirm karne ke liye 'Haan sahi hai' likhein.",
            "hi": f"कृपया पुष्टि करें: क्या डिलीवरी {d} ({s} स्लॉट) पर रीशेड्यूल करें? पुष्टि के लिए 'हाँ, सही है' लिखें।",
            "ta": f"உறுதிப்படுத்தவும்: {d} ({s} நேரம்) அன்று மறு-டெலிவரி திட்டமிடலாமா? உறுதிப்படுத்த 'ஆமாம், சரி' என பதிலளிக்கவும்.",
        }
        return msgs.get(lang, msgs["en"])

    if action == "address_update":
        line1, lm, pin = payload["line1"], payload["landmark"], payload["pincode"]
        msgs = {
            "en": f"Pincode {pin} is serviceable. Please confirm updated address: {line1}, near {lm}, {pin}?",
            "hinglish": f"Pincode {pin} serviceable hai. Kripya naya address confirm karein: {line1}, {lm} ke paas, {pin}?",
            "hi": f"पिनकोड {pin} सेवा योग्य है। कृपया नया पता पुष्टि करें: {line1}, {lm} के पास, {pin}?",
            "ta": f"பின்கோடு {pin} சேவைக்குட்பட்டது. புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, {lm} அருகில், {pin}?",
        }
        return msgs.get(lang, msgs["en"])

    if action == "prepaid":
        msgs = {
            "en": "Please confirm: switch this COD order to Prepaid? Our TMS will send you the official online payment link.",
            "hinglish": "Kripya confirm karein: kya is COD order ko Prepaid mein switch karein? TMS aapko official payment link bhejega.",
            "hi": "कृपया पुष्टि करें: क्या इस COD ऑर्डर को प्रीपेड में बदलें? TMS आपको आधिकारिक भुगतान लिंक भेजेगा।",
            "ta": "உறுதிப்படுத்தவும்: இந்த COD ஆர்டரை Prepaid ஆக மாற்றலாமா? TMS உங்களுக்கு அதிகாரப்பூர்வ கட்டண இணைப்பை அனுப்பும்.",
        }
        return msgs.get(lang, msgs["en"])

    if action == "rto":
        msgs = {
            "en": "Please confirm: you want to cancel and return (RTO) this shipment?",
            "hinglish": "Kripya confirm karein: kya aap is order ko cancel aur return (RTO) karna chahte hain?",
            "hi": "कृपया पुष्टि करें: क्या आप इस ऑर्डर को कैंसल और रिटर्न (RTO) करना चाहते हैं?",
            "ta": "உறுதிப்படுத்தவும்: இந்த ஆர்டரை ரத்து செய்து திருப்பி அனுப்ப (RTO) விரும்புகிறீர்களா?",
        }
        return msgs.get(lang, msgs["en"])

    return "Please confirm to proceed."


def _format_finalized_reply(action: str, payload: dict[str, Any], lang: str) -> str:
    if action == "reattempt":
        d, s = payload["date"], payload["slot"]
        msgs = {
            "en": f"Your re-attempt is scheduled for {d} ({s} slot). Thank you!",
            "hinglish": f"Aapki re-delivery {d} ({s} slot) ke liye schedule ho gayi hai. Dhanyavaad!",
            "hi": f"आपकी री-डिलीवरी {d} ({s} स्लॉट) के लिए शेड्यूल हो गई है। धन्यवाद!",
            "ta": f"உங்கள் மறு-டெலிவரி {d} ({s} நேரம்) அன்று திட்டமிடப்பட்டுள்ளது. நன்றி!",
        }
        return msgs.get(lang, msgs["en"])
    if action == "address_update":
        msgs = {
            "en": f"Your delivery address has been updated (Pincode {payload['pincode']}). Thank you!",
            "hinglish": f"Aapka naya delivery address update ho gaya hai (Pincode {payload['pincode']}). Dhanyavaad!",
            "hi": f"आपका डिलीवरी पता अपडेट हो गया है (पिनकोड {payload['pincode']})। धन्यवाद!",
            "ta": f"உங்கள் டெலிவரி முகவரி புதுப்பிக்கப்பட்டது (பின்கோடு {payload['pincode']}). நன்றி!",
        }
        return msgs.get(lang, msgs["en"])
    if action == "prepaid":
        msgs = {
            "en": "Your order has been switched to Prepaid. You will receive the payment link shortly from Dellivery TMS.",
            "hinglish": "Aapka order Prepaid par switch ho gaya hai. Aapko jald hi payment link mil jayega.",
            "hi": "आपका ऑर्डर प्रीपेड में बदल दिया गया है। आपको शीघ्र ही भुगतान लिंक प्राप्त होगा।",
            "ta": "உங்கள் ஆர்டர் Prepaid ஆக மாற்றப்பட்டுள்ளது. கட்டண இணைப்பு விரைவில் வரும்.",
        }
        return msgs.get(lang, msgs["en"])
    if action == "rto":
        msgs = {
            "en": "Your order has been marked for cancellation/return (RTO). Thank you.",
            "hinglish": "Aapka order cancel/return (RTO) mark kar diya gaya hai. Dhanyavaad.",
            "hi": "आपका ऑर्डर कैंसल/रिटर्न (RTO) के लिए मार्क कर दिया गया है। धन्यवाद।",
            "ta": "உங்கள் ஆர்டர் ரத்து/ரிட்டர்ன் (RTO) செய்யப்பட்டுள்ளது. நன்றி.",
        }
        return msgs.get(lang, msgs["en"])
    return "Done!"


async def log_timeline(
    db: AsyncSession,
    awb: str,
    conversation_id: str | None,
    event_type: str,
    payload: dict[str, Any],
    masker: PiiMasker | None = None,
) -> None:
    safe_payload = masker.mask_dict(payload) if masker else payload
    db.add(
        TimelineEvent(
            awb=awb,
            conversation_id=conversation_id,
            event_type=event_type,
            payload_json=json.dumps(safe_payload, ensure_ascii=False, default=str),
        )
    )


async def start_conversation(
    db: AsyncSession,
    awb: str,
    tms_api_key: str,
    tms_client: TmsClient,
    language_override: str | None = None,
) -> tuple[Conversation, list[str]]:
    khash = hash_key(tms_api_key)
    ndr = await tms_client.get_ndr_by_awb(awb, tms_api_key=tms_api_key)

    cust = ndr.get("customer") or {}
    addr = ndr.get("address") or {}
    items = ndr.get("items") or []
    brand = ndr.get("brand") or "Dellivery"
    reason_code = ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
    cod_amount = float(ndr.get("cod_amount") or 0)
    pref_lang = language_override or cust.get("preferred_language") or "en"
    if pref_lang not in ("en", "hinglish", "hi", "ta"):
        pref_lang = "en"

    # Upsert fresh TMS shipment data (Fix #2)
    shipment = await db.get(Shipment, awb)
    if not shipment:
        shipment = Shipment(awb=awb)
        db.add(shipment)

    shipment.ndr_id = str(ndr.get("ndr_id") or f"NDR-{awb}")
    shipment.brand = brand
    shipment.reason_code = reason_code
    shipment.courier_remark = str(ndr.get("courier_remark") or "")
    shipment.attempt_no = int(ndr.get("attempt_no") or 1)
    shipment.attempted_at = str(ndr.get("attempted_at") or "")
    shipment.payment_mode = str(ndr.get("payment_mode") or "COD")
    shipment.cod_amount = cod_amount
    shipment.customer_name_enc = encrypt_secret(str(cust.get("name") or ""))
    shipment.customer_phone_enc = encrypt_secret(str(cust.get("phone") or ""))
    shipment.address_json_enc = encrypt_secret(json.dumps(addr))
    shipment.items_json = json.dumps(items)
    shipment.tms_status = str(ndr.get("status") or "open")
    shipment.tms_api_key_hash = khash

    conv_id = str(uuid.uuid4())
    conv = Conversation(
        id=conv_id,
        awb=awb,
        language=pref_lang,
        status="active",
        tms_api_key_enc=encrypt_secret(tms_api_key) if tms_api_key else "",
        tms_api_key_hash=khash,
    )
    db.add(conv)
    await db.flush()

    masker = PiiMasker(
        {
            "name": cust.get("name"),
            "phone": cust.get("phone"),
            "address": addr,
        }
    )

    await log_timeline(
        db,
        awb,
        conv_id,
        "ndr_fetched",
        {"ndr_id": shipment.ndr_id, "reason_code": reason_code, "brand": brand},
        masker,
    )

    name_token = masker.mask_text(str(cust.get("name") or "")) or "there"
    opening_masked = build_opening_message(
        reason_code=reason_code,
        brand=brand,
        awb=awb,
        cod_amount=cod_amount,
        customer_name_token=name_token,
        language=pref_lang,
    )
    opening_text = masker.unmask_text(opening_masked)

    db.add(
        Message(
            conversation_id=conv_id,
            sender="agent",
            text=opening_text,
            masked_prompt_preview=json.dumps({"opening_masked": opening_masked}),
        )
    )
    await log_timeline(
        db,
        awb,
        conv_id,
        "message_out",
        {"sender": "agent", "text": opening_text, "language": pref_lang},
        masker,
    )
    await db.commit()
    return conv, [opening_text]


async def _execute_tms_write(
    db: AsyncSession,
    conv: Conversation,
    shipment: Shipment,
    action: str,
    payload: dict[str, Any],
    tms_api_key: str,
    tms_client: TmsClient,
    masker: PiiMasker,
) -> None:
    endpoint_map = {
        "reattempt": f"/v1/shipments/{shipment.awb}/reattempt",
        "address_update": f"/v1/shipments/{shipment.awb}/address",
        "prepaid": f"/v1/shipments/{shipment.awb}/payment-mode",
        "rto": f"/v1/shipments/{shipment.awb}/rto",
        "opt_out": f"/v1/shipments/{shipment.awb}/opt-out",
    }
    endpoint = endpoint_map[action]
    await log_timeline(
        db,
        shipment.awb,
        conv.id,
        "tms_write_attempt",
        {"action": action, "endpoint": endpoint, "payload": payload},
        masker,
    )
    resp, reconciled = await tms_client.write_with_idempotency(
        db, shipment.awb, endpoint, payload, tms_api_key=tms_api_key
    )
    if reconciled:
        await log_timeline(
            db,
            shipment.awb,
            conv.id,
            "tms_reconciled",
            {"action": action, "response": resp},
            masker,
        )
    else:
        await log_timeline(
            db,
            shipment.awb,
            conv.id,
            "tms_write_succeeded",
            {"action": action, "response": resp},
            masker,
        )


async def process_customer_message(
    db: AsyncSession,
    conv_id: str,
    text: str,
    tms_client: TmsClient,
) -> list[str]:
    conv = await db.get(Conversation, conv_id)
    if not conv:
        raise ValueError(f"Conversation {conv_id} not found")

    shipment = await db.get(Shipment, conv.awb)
    if not shipment:
        raise ValueError(f"Shipment {conv.awb} not found")

    # Decrypt tenant key stored securely on conversation (Fix #1)
    tms_api_key = decrypt_secret(conv.tms_api_key_enc or "")

    cust_name = decrypt_secret(shipment.customer_name_enc or "")
    cust_phone = decrypt_secret(shipment.customer_phone_enc or "")
    addr = json.loads(decrypt_secret(shipment.address_json_enc or "") or "{}")

    masker = PiiMasker(
        {"name": cust_name, "phone": cust_phone, "address": addr}
    )

    # Record incoming customer message
    db.add(Message(conversation_id=conv_id, sender="customer", text=text))
    await log_timeline(
        db,
        shipment.awb,
        conv_id,
        "message_in",
        {"sender": "customer", "text": text},
        masker,
    )

    # If already opted out, send nothing
    if conv.opted_out or conv.status == "opted_out":
        await db.commit()
        return []

    # If human takeover is active, do not auto-reply
    if conv.human_takeover:
        await db.commit()
        return []

    # Load brand config
    brand_cfg = await db.get(BrandConfig, shipment.brand)
    tone = brand_cfg.tone if brand_cfg else "warm, helpful, concise"
    allowed_actions = (
        json.loads(brand_cfg.allowed_actions_json)
        if brand_cfg
        else ["reattempt", "address_update", "prepaid", "rto"]
    )

    # Build masked history
    msg_rows = (
        await db.execute(
            select(Message).where(Message.conversation_id == conv_id).order_by(Message.id)
        )
    ).scalars().all()
    masked_history = [
        {"sender": m.sender, "text": masker.mask_text(m.text)} for m in msg_rows[:-1]
    ]
    masked_latest = masker.mask_text(text)

    await log_timeline(
        db,
        shipment.awb,
        conv_id,
        "pii_masked",
        {"masked_latest": masked_latest},
        masker,
    )

    awaiting = conv.status == "awaiting_confirmation" and bool(conv.pending_action_json)
    decision, prompt_preview, tok_in, tok_out, cost_inr = await run_llm_decision(
        masked_history=masked_history,
        masked_latest_message=masked_latest,
        reason_code=shipment.reason_code,
        brand=shipment.brand,
        tone=tone,
        allowed_actions=allowed_actions,
        awaiting_confirmation=awaiting,
        current_lang=conv.language,
    )

    conv.language = decision.detected_language
    conv.llm_tokens_in += tok_in
    conv.llm_tokens_out += tok_out
    conv.llm_cost_inr = round(conv.llm_cost_inr + cost_inr, 6)

    await log_timeline(
        db,
        shipment.awb,
        conv_id,
        "llm_decision",
        {
            "intent": decision.intent,
            "language": decision.detected_language,
            "tokens": tok_in + tok_out,
            "cost_inr": cost_inr,
        },
        masker,
    )

    reply_text = decision.reply_text

    # 1. Immediate STOP opt-out (Fix #3: no confirmation prompt, call /opt-out immediately)
    if decision.intent == "opt_out":
        conv.opted_out = True
        conv.status = "opted_out"
        conv.final_action = "opt_out"
        conv.pending_action_json = None
        conv.resolved_at = _utcnow()
        shipment.tms_status = "opted_out"
        await _execute_tms_write(
            db, conv, shipment, "opt_out", {}, tms_api_key, tms_client, masker
        )
        await log_timeline(db, shipment.awb, conv_id, "opt_out", {"immediate": True}, masker)

    # 2. Abuse -> close politely without write-back
    elif decision.intent == "abuse_close":
        if conv.status not in ("resolved", "opted_out"):
            conv.status = "closed_politely"
            conv.final_action = "close_politely"
            conv.resolved_at = _utcnow()

    # 3. Off-topic or discount/refund bait -> keep conversation open (never reopen resolved/closed ones)
    elif decision.intent in ("off_topic_redirect", "discount_or_refund_bait", "clarify"):
        if conv.status not in ("resolved", "opted_out", "closed_politely"):
            conv.status = "active"

    # 4. Confirm pending action -> execute TMS write-back BEFORE returning
    elif decision.intent == "confirm_pending" and awaiting:
        pending = json.loads(conv.pending_action_json or "{}")
        act = pending["action"]
        payload = pending["payload"]
        await _execute_tms_write(
            db, conv, shipment, act, payload, tms_api_key, tms_client, masker
        )
        conv.status = "resolved"
        conv.final_action = act
        conv.pending_action_json = None
        conv.resolved_at = _utcnow()
        conv.updated_at = _utcnow()
        shipment.tms_status = act
        reply_text = _format_finalized_reply(act, payload, conv.language)
        await log_timeline(
            db, shipment.awb, conv_id, "resolved", {"final_action": act}, masker
        )

    # 5. Collect & validate slots -> stage pending_action and ask confirmation
    elif decision.intent == "reattempt":
        date_str, err = resolve_reattempt_date(day_offset=decision.day_offset)
        slot = decision.slot or "morning"
        if err or not date_str:
            reply_text = "Please choose a delivery date between today and 3 days ahead (excluding Sunday), with a morning, afternoon, or evening slot."
        else:
            payload = {"date": date_str, "slot": slot, "note": "Rescheduled via NDR Rescue AI"}
            conv.pending_action_json = json.dumps({"action": "reattempt", "payload": payload})
            conv.status = "awaiting_confirmation"
            reply_text = _format_confirmation_prompt("reattempt", payload, conv.language)

    elif decision.intent == "address_update":
        pin = (decision.pincode or "").strip()
        if not validate_pincode_format(pin):
            await log_timeline(
                db,
                shipment.awb,
                conv_id,
                "pincode_check",
                {"pincode": pin, "valid": False, "reason": "invalid_format"},
                masker,
            )
            msgs = {
                "en": f"The pincode '{pin}' is invalid. Please provide a valid 6-digit serviceable Indian pincode.",
                "hinglish": f"Pincode '{pin}' galat hai. Kripya ek valid 6-digit pincode batayein.",
                "hi": f"पिनकोड '{pin}' अमान्य है। कृपया एक सही 6-अंकीय पिनकोड बताएं।",
                "ta": f"பின்கோடு '{pin}' தவறானது. சரியான 6 இலக்க பின்கோடை வழங்கவும்.",
            }
            reply_text = msgs.get(conv.language, msgs["en"])
        else:
            svc = await check_pincode_serviceability(
                pin, tms_client=tms_client, tms_api_key=tms_api_key
            )
            await log_timeline(db, shipment.awb, conv_id, "pincode_check", svc, masker)
            if not svc.get("serviceable"):
                reply_text = f"Sorry, pincode {pin} is not serviceable ({svc.get('reason')}). Please share an alternate serviceable 6-digit pincode."
            else:
                unmasked_line1 = masker.unmask_text(decision.line1 or addr.get("line1") or "")
                payload = {
                    "line1": unmasked_line1,
                    "landmark": masker.unmask_text(decision.landmark or "Near main road"),
                    "city": svc.get("city") or addr.get("city") or "",
                    "pincode": pin,
                }
                conv.pending_action_json = json.dumps(
                    {"action": "address_update", "payload": payload}
                )
                conv.status = "awaiting_confirmation"
                reply_text = _format_confirmation_prompt(
                    "address_update", payload, conv.language
                )

    elif decision.intent == "prepaid":
        payload = {"mode": "prepaid"}
        conv.pending_action_json = json.dumps({"action": "prepaid", "payload": payload})
        conv.status = "awaiting_confirmation"
        reply_text = _format_confirmation_prompt("prepaid", payload, conv.language)

    elif decision.intent == "rto":
        payload = {"reason": decision.rto_reason or "Customer requested return/cancellation"}
        conv.pending_action_json = json.dumps({"action": "rto", "payload": payload})
        conv.status = "awaiting_confirmation"
        reply_text = _format_confirmation_prompt("rto", payload, conv.language)

    reply_text, _ = sanitize_agent_output(reply_text, conv.language)

    db.add(
        Message(
            conversation_id=conv_id,
            sender="agent",
            text=reply_text,
            masked_prompt_preview=json.dumps(prompt_preview, ensure_ascii=False),
        )
    )
    await log_timeline(
        db,
        shipment.awb,
        conv_id,
        "message_out",
        {"sender": "agent", "text": reply_text},
        masker,
    )
    await db.commit()
    return [reply_text]
