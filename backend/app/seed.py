import json
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import ROOT_DIR
from app.models import Conversation, Message, Shipment, TimelineEvent
from app.pii_masker import PiiMasker, encrypt_secret


async def seed_demo_data_if_empty(db: AsyncSession) -> None:
    count = (await db.execute(select(func.count(Shipment.awb)))).scalar() or 0
    if count > 0:
        return

    ndr_path = ROOT_DIR / "pilot_pack" / "ndr_events.jsonl"
    if not ndr_path.exists():
        return

    selected: list[dict] = []
    seen_combos: set[tuple[str, str]] = set()
    with open(ndr_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            combo = (row["reason_code"], row["brand"])
            if combo not in seen_combos or len(selected) < 25:
                seen_combos.add(combo)
                selected.append(row)
            if len(selected) >= 25:
                break

    now = datetime.now(timezone.utc)
    demo_states = [
        ("resolved", "reattempt", "en", False, False, "Rescheduled for tomorrow morning slot."),
        ("resolved", "address_update", "hinglish", False, False, "Address updated with landmark & verified pincode 560038."),
        ("resolved", "prepaid", "hi", False, False, "Switched COD to Prepaid; payment link triggered."),
        ("opted_out", "opt_out", "en", False, True, "Customer replied STOP. Opt-out applied immediately."),
        ("active", None, "ta", True, False, "Human takeover active — Ops agent assisting customer."),
        ("active", None, "hinglish", False, False, "Awaiting customer reply (1 polite reminder sent)."),
    ]

    for idx, row in enumerate(selected):
        cust = row.get("customer") or {}
        addr = row.get("address") or {}
        awb = row["awb"]
        s = Shipment(
            awb=awb,
            ndr_id=row["ndr_id"],
            brand=row["brand"],
            reason_code=row["reason_code"],
            courier_remark=row.get("courier_remark", ""),
            attempt_no=int(row.get("attempt_no", 1)),
            attempted_at=row.get("attempted_at", ""),
            payment_mode=row.get("payment_mode", "COD"),
            cod_amount=float(row.get("cod_amount", 0)),
            customer_name_enc=encrypt_secret(str(cust.get("name", ""))),
            customer_phone_enc=encrypt_secret(str(cust.get("phone", ""))),
            address_json_enc=encrypt_secret(json.dumps(addr)),
            items_json=json.dumps(row.get("items", [])),
            tms_status="open",
        )
        db.add(s)

        if idx < len(demo_states):
            st, final_act, lang, takeover, opted_out, note = demo_states[idx]
            cid = str(uuid.uuid4())
            created = now - timedelta(minutes=45 - idx * 5)
            resolved_at = (created + timedelta(minutes=12)) if st in ("resolved", "opted_out") else None
            if final_act:
                s.tms_status = final_act
            conv = Conversation(
                id=cid,
                awb=awb,
                language=lang,
                status=st,
                final_action=final_act,
                reminder_sent=(idx == 5),
                human_takeover=takeover,
                opted_out=opted_out,
                llm_tokens_in=420,
                llm_tokens_out=140,
                llm_cost_inr=0.006258,
                created_at=created,
                resolved_at=resolved_at,
            )
            db.add(conv)
            masker = PiiMasker({"name": cust.get("name"), "phone": cust.get("phone"), "address": addr})
            db.add(
                Message(
                    conversation_id=cid,
                    sender="agent",
                    text=f"Hi {cust.get('name', 'there')}, regarding your {row['brand']} order ({awb}): {note}",
                    masked_prompt_preview=json.dumps({"masked": f"Hi [NAME_1], regarding your {row['brand']} order ({awb})"}),
                    created_at=created,
                )
            )
            if idx != 5:
                db.add(
                    Message(
                        conversation_id=cid,
                        sender="customer",
                        text="STOP" if opted_out else "Yes, please proceed.",
                        created_at=created + timedelta(minutes=3),
                    )
                )
            db.add(
                TimelineEvent(
                    awb=awb,
                    conversation_id=cid,
                    event_type="ndr_fetched",
                    payload_json=json.dumps(masker.mask_dict({"ndr_id": row["ndr_id"], "reason_code": row["reason_code"], "brand": row["brand"]})),
                    created_at=created,
                )
            )
            if final_act:
                db.add(
                    TimelineEvent(
                        awb=awb,
                        conversation_id=cid,
                        event_type="resolved" if st == "resolved" else "opt_out",
                        payload_json=json.dumps({"final_action": final_act}),
                        created_at=resolved_at or now,
                    )
                )
            if idx == 5:
                db.add(
                    TimelineEvent(
                        awb=awb,
                        conversation_id=cid,
                        event_type="reminder_sent",
                        payload_json=json.dumps({"reminder_count": 1}),
                        created_at=created + timedelta(minutes=30),
                    )
                )

    await db.commit()
