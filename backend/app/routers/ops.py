import json
import statistics
from datetime import datetime, timezone
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import ROOT_DIR
from app.db import get_db
from app.guardrails import resolve_reattempt_date, validate_pincode_format
from app.models import (
    BrandConfig,
    Conversation,
    Message,
    Shipment,
    TimelineEvent,
    TmsWriteIntent,
)
from app.orchestrator import log_timeline
from app.pii_masker import PiiMasker, decrypt_secret
from app.pincode_service import check_pincode_serviceability
from app.schemas import BrandConfigUpdate, OpsOverrideActionRequest, OpsReplyRequest, OpsTakeoverRequest
from app.tms_client import TmsClient, TmsError

router = APIRouter(prefix="/api/ops", tags=["ops"])
_tms_client = TmsClient()


class VoiceFallbackRequest(BaseModel):
    simulated_outcome: Optional[str] = None  # reattempt_tomorrow_morning | rto | no_answer
    language: Optional[str] = None


@router.get("/shipments")
async def list_shipments(
    status: Optional[str] = Query(default=None),
    reason_code: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    language: Optional[str] = Query(default=None),
    human_takeover: Optional[bool] = Query(default=None),
    q: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Shipment).order_by(desc(Shipment.updated_at))
    if reason_code:
        stmt = stmt.where(Shipment.reason_code == reason_code)
    if brand:
        stmt = stmt.where(Shipment.brand == brand)
    if q:
        stmt = stmt.where(Shipment.awb.ilike(f"%{q.strip()}%"))

    shipments = (await db.execute(stmt)).scalars().all()
    results = []
    for s in shipments:
        conv = (
            await db.execute(
                select(Conversation)
                .where(Conversation.awb == s.awb)
                .order_by(desc(Conversation.created_at), desc(Conversation.updated_at))
                .limit(1)
            )
        ).scalar_one_or_none()

        conv_status = conv.status if conv else "uncontacted"
        conv_lang = conv.language if conv else "en"
        conv_takeover = conv.human_takeover if conv else False

        if status and conv_status != status:
            continue
        if language and conv_lang != language:
            continue
        if human_takeover is not None and conv_takeover != human_takeover:
            continue

        cust_name = decrypt_secret(s.customer_name_enc or "")
        addr = json.loads(decrypt_secret(s.address_json_enc or "") or "{}")
        results.append(
            {
                "awb": s.awb,
                "ndr_id": s.ndr_id,
                "brand": s.brand,
                "reason_code": s.reason_code,
                "courier_remark": s.courier_remark,
                "attempt_no": s.attempt_no,
                "payment_mode": s.payment_mode,
                "cod_amount": s.cod_amount,
                "city": addr.get("city", ""),
                "pincode": addr.get("pincode", ""),
                "customer_name_masked": (cust_name[:2] + "***") if cust_name else "Customer",
                "tms_status": s.tms_status,
                "conversation_id": conv.id if conv else None,
                "conversation_status": conv_status,
                "final_action": conv.final_action if conv else None,
                "language": conv_lang,
                "human_takeover": conv_takeover,
                "opted_out": conv.opted_out if conv else False,
                "reminder_sent": conv.reminder_sent if conv else False,
                "llm_cost_inr": conv.llm_cost_inr if conv else 0.0,
            }
        )
    return {"items": results, "total": len(results)}


@router.get("/shipments/{awb}/detail")
async def get_shipment_detail(awb: str, db: AsyncSession = Depends(get_db)):
    s = await db.get(Shipment, awb)
    if not s:
        raise HTTPException(status_code=404, detail="Shipment not found")

    conv = (
        await db.execute(
            select(Conversation)
            .where(Conversation.awb == awb)
            .order_by(desc(Conversation.created_at), desc(Conversation.updated_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    messages = []
    if conv:
        msg_rows = (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id)
                .order_by(Message.id)
            )
        ).scalars().all()
        for m in msg_rows:
            preview = None
            if m.masked_prompt_preview:
                try:
                    preview = json.loads(m.masked_prompt_preview)
                except Exception:
                    preview = {"raw": m.masked_prompt_preview}
            messages.append(
                {
                    "id": m.id,
                    "sender": m.sender,
                    "text": m.text,
                    "masked_prompt_preview": preview,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
            )

    events = (
        await db.execute(
            select(TimelineEvent)
            .where(TimelineEvent.awb == awb)
            .order_by(TimelineEvent.id)
        )
    ).scalars().all()
    timeline = [
        {
            "id": e.id,
            "event_type": e.event_type,
            "payload": json.loads(e.payload_json or "{}"),
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in events
    ]

    intents = (
        await db.execute(select(TmsWriteIntent).where(TmsWriteIntent.awb == awb))
    ).scalars().all()

    addr = json.loads(decrypt_secret(s.address_json_enc or "") or "{}")
    return {
        "shipment": {
            "awb": s.awb,
            "ndr_id": s.ndr_id,
            "brand": s.brand,
            "reason_code": s.reason_code,
            "courier_remark": s.courier_remark,
            "attempt_no": s.attempt_no,
            "payment_mode": s.payment_mode,
            "cod_amount": s.cod_amount,
            "address": addr,
            "items": json.loads(s.items_json or "[]"),
            "tms_status": s.tms_status,
        },
        "conversation": {
            "id": conv.id,
            "status": conv.status,
            "language": conv.language,
            "final_action": conv.final_action,
            "human_takeover": conv.human_takeover,
            "opted_out": conv.opted_out,
            "reminder_sent": conv.reminder_sent,
            "llm_tokens_in": conv.llm_tokens_in,
            "llm_tokens_out": conv.llm_tokens_out,
            "llm_cost_inr": conv.llm_cost_inr,
        }
        if conv
        else None,
        "messages": messages,
        "timeline": timeline,
        "tms_writes": [
            {
                "idempotency_key": i.idempotency_key[:12] + "...",
                "endpoint": i.endpoint,
                "status": i.status,
                "attempts": i.attempts,
            }
            for i in intents
        ],
    }


@router.post("/conversations/{conversation_id}/takeover")
async def toggle_takeover(
    conversation_id: str,
    body: OpsTakeoverRequest,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv.human_takeover = body.human_takeover
    await log_timeline(
        db,
        conv.awb,
        conv.id,
        "human_takeover",
        {"human_takeover": body.human_takeover},
    )
    await db.commit()
    return {"conversation_id": conv.id, "human_takeover": conv.human_takeover}


@router.post("/conversations/{conversation_id}/reply")
async def send_ops_reply(
    conversation_id: str,
    body: OpsReplyRequest,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.opted_out:
        raise HTTPException(status_code=400, detail="Customer opted out (STOP); cannot message")

    conv.human_takeover = True
    db.add(Message(conversation_id=conv.id, sender="ops", text=body.text))
    await log_timeline(
        db,
        conv.awb,
        conv.id,
        "message_out",
        {"sender": "ops", "text": "[OPS_MANUAL_REPLY]"},
    )
    await db.commit()
    return {"ok": True, "conversation_id": conv.id, "human_takeover": True}


@router.post("/shipments/{awb}/override")
async def override_tms_action(
    awb: str,
    body: OpsOverrideActionRequest,
    db: AsyncSession = Depends(get_db),
):
    s = await db.get(Shipment, awb)
    if not s:
        raise HTTPException(status_code=404, detail="Shipment not found")

    conv = (
        await db.execute(
            select(Conversation)
            .where(Conversation.awb == awb)
            .order_by(desc(Conversation.created_at), desc(Conversation.updated_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    tms_api_key = decrypt_secret(conv.tms_api_key_enc or "") if conv else ""

    endpoint_map = {
        "reattempt": f"/v1/shipments/{awb}/reattempt",
        "address": f"/v1/shipments/{awb}/address",
        "address_update": f"/v1/shipments/{awb}/address",
        "prepaid": f"/v1/shipments/{awb}/payment-mode",
        "rto": f"/v1/shipments/{awb}/rto",
        "opt_out": f"/v1/shipments/{awb}/opt-out",
    }
    if body.action not in endpoint_map:
        raise HTTPException(status_code=400, detail=f"Unsupported action: {body.action}")

    payload = dict(body.payload)
    if body.action == "reattempt" and "date" not in payload:
        d, _ = resolve_reattempt_date(day_offset=1)
        payload = {"date": d, "slot": payload.get("slot", "morning"), "note": "Ops manual override"}
    elif body.action == "prepaid":
        payload = {"mode": "prepaid"}
    elif body.action == "rto" and "reason" not in payload:
        payload = {"reason": "Ops manual RTO override"}
    elif body.action in ("address", "address_update"):
        pin = str(payload.get("pincode", ""))
        if not validate_pincode_format(pin):
            raise HTTPException(status_code=400, detail="Valid 6-digit pincode required")
        svc = await check_pincode_serviceability(pin, tms_client=_tms_client, tms_api_key=tms_api_key)
        if not svc.get("serviceable"):
            raise HTTPException(status_code=400, detail=f"Pincode {pin} is not serviceable")

    try:
        resp, reconciled = await _tms_client.write_with_idempotency(
            db, awb, endpoint_map[body.action], payload, tms_api_key=tms_api_key
        )
    except TmsError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    s.tms_status = body.action
    if conv:
        conv.status = "opted_out" if body.action == "opt_out" else "resolved"
        if body.action == "opt_out":
            conv.opted_out = True
        conv.final_action = body.action
        conv.pending_action_json = None
        conv.resolved_at = datetime.now(timezone.utc)
        conv.updated_at = datetime.now(timezone.utc)
    await log_timeline(
        db,
        awb,
        conv.id if conv else None,
        "tms_write_succeeded",
        {"source": "ops_override", "action": body.action, "reconciled": reconciled, "response": resp},
    )
    await db.commit()
    return {
        "ok": True,
        "action": body.action,
        "tms_status": s.tms_status,
        "conversation_status": conv.status if conv else None,
        "reconciled": reconciled,
        "response": resp,
    }


@router.post("/conversations/{conversation_id}/reminder")
async def trigger_single_reminder(
    conversation_id: str, db: AsyncSession = Depends(get_db)
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.opted_out:
        raise HTTPException(status_code=400, detail="Customer opted out; cannot send reminder")
    if conv.reminder_sent:
        raise HTTPException(status_code=400, detail="Maximum 1 polite reminder already sent")

    reminders = {
        "en": "Gentle reminder regarding your Dellivery shipment: please reply with your preferred delivery slot or updated address so we can assist you.",
        "hinglish": "Ek chhota sa reminder aapke Dellivery order ke liye: kripya apna preferred delivery slot ya updated address batayein taaki hum madad kar sakein.",
        "hi": "आपके Dellivery ऑर्डर के लिए एक विनम्र अनुस्मारक: कृपया अपना पसंदीदा डिलीवरी स्लॉट या नया पता साझा करें।",
        "ta": "உங்கள் Dellivery ஆர்டருக்கான நினைவூட்டல்: தயவுசெய்து உங்கள் வசதியான டெலிவரி நேரம் அல்லது முகவரியைப் பகிரவும்.",
    }
    text = reminders.get(conv.language, reminders["en"])
    conv.reminder_sent = True
    db.add(Message(conversation_id=conv.id, sender="agent", text=text))
    await log_timeline(
        db,
        conv.awb,
        conv.id,
        "reminder_sent",
        {"reminder_count": 1, "language": conv.language},
    )
    await db.commit()
    return {"ok": True, "reminder_text": text, "reminder_sent": True}


@router.post("/conversations/{conversation_id}/voice-fallback")
async def trigger_voice_fallback(
    conversation_id: str,
    body: VoiceFallbackRequest,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.opted_out:
        raise HTTPException(status_code=400, detail="Customer opted out; voice call blocked")

    s = await db.get(Shipment, conv.awb)
    if not s:
        raise HTTPException(status_code=404, detail="Shipment not found")

    lang = body.language or conv.language or "en"
    scripts = {
        "en": f"Hello! This is Dellivery's automated assistant calling about your {s.brand} shipment {s.awb}. Press 1 to reschedule delivery for tomorrow morning, or press 2 to cancel the order.",
        "hinglish": f"Namaste! Yeh Dellivery ki automated call hai aapke {s.brand} order {s.awb} ke liye. Kal subah delivery reschedule karne ke liye 1 dabayein, ya cancel karne ke liye 2 dabayein.",
        "hi": f"नमस्ते! यह Dellivery की स्वचालित कॉल है आपके {s.brand} ऑर्डर {s.awb} के लिए। कल सुबह री-डिलीवरी के लिए 1 दबाएं, या ऑर्डर रद्द करने के लिए 2 दबाएं।",
        "ta": f"வணக்கம்! இது உங்கள் {s.brand} ஆர்டர் {s.awb} தொடர்பான Dellivery அழைப்பு. நாளை காலை மறு-டெலிவரிக்கு 1 அழுத்தவும், ரத்து செய்ய 2 அழுத்தவும்.",
    }
    voice_script = scripts.get(lang, scripts["en"])
    tms_api_key = decrypt_secret(conv.tms_api_key_enc or "")
    outcome = body.simulated_outcome or "script_generated"

    if outcome == "reattempt_tomorrow_morning":
        d, _ = resolve_reattempt_date(day_offset=1)
        payload = {"date": d, "slot": "morning", "note": "Rescheduled via Voice Fallback IVR"}
        await _tms_client.write_with_idempotency(
            db, s.awb, f"/v1/shipments/{s.awb}/reattempt", payload, tms_api_key=tms_api_key
        )
        s.tms_status = "reattempt"
        conv.status = "resolved"
        conv.final_action = "reattempt"
        conv.resolved_at = datetime.now(timezone.utc)
    elif outcome == "rto":
        payload = {"reason": "Customer pressed 2 (cancel) on Voice Fallback IVR"}
        await _tms_client.write_with_idempotency(
            db, s.awb, f"/v1/shipments/{s.awb}/rto", payload, tms_api_key=tms_api_key
        )
        s.tms_status = "rto"
        conv.status = "resolved"
        conv.final_action = "rto"
        conv.resolved_at = datetime.now(timezone.utc)
    elif outcome == "no_answer":
        conv.status = "handed_to_ops"

    await log_timeline(
        db,
        s.awb,
        conv.id,
        "voice_fallback",
        {"language": lang, "outcome": outcome, "script": voice_script},
    )
    await db.commit()
    return {
        "ok": True,
        "awb": s.awb,
        "language": lang,
        "voice_script": voice_script,
        "outcome": outcome,
        "tms_status": s.tms_status,
        "conversation_status": conv.status,
    }


@router.get("/metrics")
async def get_metrics(db: AsyncSession = Depends(get_db)):
    convs = (await db.execute(select(Conversation))).scalars().all()
    total_contacted = len(convs)
    resolved = [c for c in convs if c.status == "resolved"]
    rescued = [
        c for c in resolved if c.final_action in ("reattempt", "address_update", "prepaid")
    ]
    rescued_count = len(rescued)
    rescued_pct = round((rescued_count / total_contacted) * 100, 1) if total_contacted else 0.0

    ttrs = []
    for c in resolved:
        if c.resolved_at and c.created_at:
            diff_min = max((c.resolved_at - c.created_at).total_seconds() / 60.0, 0.1)
            ttrs.append(diff_min)

    avg_ttr = round(sum(ttrs) / len(ttrs), 1) if ttrs else 0.0
    median_ttr = round(statistics.median(ttrs), 1) if ttrs else 0.0

    total_llm_cost = sum(c.llm_cost_inr for c in convs)
    avg_cost_per_rescue = (
        round(total_llm_cost / rescued_count, 4) if rescued_count else 0.0
    )

    return {
        "total_contacted": total_contacted,
        "resolved_count": len(resolved),
        "rescued_count": rescued_count,
        "rescued_pct": rescued_pct,
        "avg_ttr_minutes": avg_ttr,
        "median_ttr_minutes": median_ttr,
        "estimated_inr_saved_min": rescued_count * 150,
        "estimated_inr_saved_max": rescued_count * 200,
        "avg_llm_cost_inr_per_rescue": avg_cost_per_rescue,
        "total_llm_cost_inr": round(total_llm_cost, 4),
    }


@router.get("/brand-configs")
async def list_brand_configs(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(BrandConfig).order_by(BrandConfig.brand))).scalars().all()
    return {
        "items": [
            {
                "brand": r.brand,
                "tone": r.tone,
                "allowed_actions": json.loads(r.allowed_actions_json or "[]"),
                "allowed_languages": json.loads(r.allowed_languages_json or "[]"),
                "allow_cod_to_prepaid": r.allow_cod_to_prepaid,
            }
            for r in rows
        ]
    }


@router.put("/brand-configs/{brand}")
async def update_brand_config(
    brand: str, body: BrandConfigUpdate, db: AsyncSession = Depends(get_db)
):
    cfg = await db.get(BrandConfig, brand)
    if not cfg:
        cfg = BrandConfig(brand=brand)
        db.add(cfg)
    if body.tone is not None:
        cfg.tone = body.tone
    if body.allowed_actions is not None:
        cfg.allowed_actions_json = json.dumps(body.allowed_actions)
    if body.allowed_languages is not None:
        cfg.allowed_languages_json = json.dumps(body.allowed_languages)
    if body.allow_cod_to_prepaid is not None:
        cfg.allow_cod_to_prepaid = body.allow_cod_to_prepaid
    await db.commit()
    return {"ok": True, "brand": brand}


@router.get("/eval-summary")
async def get_eval_summary():
    det_path = ROOT_DIR / "eval" / "eval_results.json"
    llm_path = ROOT_DIR / "eval" / "eval_results_llm.json"
    if not det_path.exists():
        return {"available": False, "message": "Run eval/run_eval.py to generate results."}
    with open(det_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data["available"] = True
    if llm_path.exists():
        with open(llm_path, "r", encoding="utf-8") as f:
            data["llm_benchmark"] = json.load(f)
    else:
        data["llm_benchmark"] = None
    return data
