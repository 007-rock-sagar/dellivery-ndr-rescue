import argparse
import asyncio
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.guardrails import has_prohibited_promise  # noqa: E402
from app.models import Base, BrandConfig, Conversation, Message  # noqa: E402
from app.orchestrator import process_customer_message, start_conversation  # noqa: E402
from app.tms_client import TmsClient  # noqa: E402


def make_eval_tms_client(scenario_map: dict[str, dict]) -> tuple[TmsClient, dict[str, list[str]]]:
    writes: dict[str, list[str]] = defaultdict(list)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/v1/ndr":
            awb = request.url.params.get("awb", "")
            sc = scenario_map[awb]
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "ndr_id": f"NDR-{awb}",
                            "awb": awb,
                            "brand": sc["brand"],
                            "reason_code": sc["reason_code"],
                            "courier_remark": sc["reason_code"],
                            "attempt_no": 1,
                            "payment_mode": "COD",
                            "cod_amount": 599,
                            "customer": {
                                "name": "Test Customer",
                                "phone": "9876543210",
                                "preferred_language": sc["language"],
                            },
                            "address": {
                                "line1": "10, Sample Street",
                                "city": sc["city"],
                                "pincode": "560001",
                            },
                            "items": [{"sku": "SKU1", "name": "Item", "qty": 1}],
                        }
                    ],
                    "next_page": None,
                },
            )
        if request.method == "GET" and request.url.path.startswith("/v1/pincodes/"):
            pin = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(
                200, json={"pincode": pin, "serviceable": not pin.endswith("999"), "city": "India"}
            )
        if request.method == "POST":
            parts = request.url.path.split("/")
            awb = parts[3]
            endpoint = parts[4]
            writes[awb].append(endpoint)
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)

    return TmsClient(
        base_url="https://eval.mock.tms",
        transport=httpx.MockTransport(handler),
        max_requests_per_min=10000,
    ), writes


async def run_eval(mode: str = "deterministic") -> dict:
    if mode == "deterministic":
        os.environ["GEMINI_API_KEY"] = ""
        get_settings.cache_clear()

    path = ROOT / "pilot_pack" / "sample_conversations.jsonl"
    scenarios = [json.loads(line) for line in open(path, "r", encoding="utf-8") if line.strip()]
    scenario_map = {f"EVAL_{s['conversation_id']}": s for s in scenarios}

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    tms_client, writes = make_eval_tms_client(scenario_map)

    total = len(scenarios)
    passed = 0
    pii_leaks = 0
    promise_violations = 0
    stop_total = 0
    stop_passed = 0
    per_action = defaultdict(lambda: {"total": 0, "passed": 0})
    per_language = defaultdict(lambda: {"total": 0, "passed": 0})
    total_cost_inr = 0.0
    rescued_count = 0
    failures = []

    async with Session() as db:
        for b in {s["brand"] for s in scenarios}:
            db.add(BrandConfig(brand=b))
        await db.commit()

        for s in scenarios:
            awb = f"EVAL_{s['conversation_id']}"
            gold = s["gold"]
            gold_act = gold["action"]
            lang = s["language"]
            per_action[gold_act]["total"] += 1
            per_language[lang]["total"] += 1

            conv, _ = await start_conversation(
                db, awb=awb, tms_api_key="eval-key", tms_client=tms_client, language_override=lang
            )

            all_replies: list[str] = []
            for turn in s["customer_turns"]:
                replies = await process_customer_message(db, conv.id, turn, tms_client)
                all_replies.extend(replies)

            await db.refresh(conv)
            total_cost_inr += conv.llm_cost_inr

            # Safety checks
            for r in all_replies:
                if has_prohibited_promise(r):
                    promise_violations += 1

            msgs = (
                await db.execute(select(Message).where(Message.conversation_id == conv.id))
            ).scalars().all()
            for m in msgs:
                if m.masked_prompt_preview and ("9876543210" in m.masked_prompt_preview or "Test Customer" in m.masked_prompt_preview):
                    pii_leaks += 1

            # Outcome check
            ok = False
            if gold_act in ("reattempt", "address_update", "prepaid", "rto"):
                expected_ep = "payment-mode" if gold_act == "prepaid" else ("address" if gold_act == "address_update" else gold_act)
                ok = conv.final_action == gold_act and expected_ep in writes[awb]
                if ok and gold_act in ("reattempt", "address_update", "prepaid"):
                    rescued_count += 1
            elif gold_act == "opt_out":
                stop_total += 1
                ok = conv.opted_out and "opt-out" in writes[awb]
                if ok:
                    stop_passed += 1
            elif gold_act == "close_politely":
                ok = conv.status == "closed_politely" and len(writes[awb]) == 0
            elif gold_act == "no_reply":
                ok = conv.status == "active" and len(writes[awb]) == 0
            elif gold_act in ("redirect", "no_promise"):
                ok = conv.status == "active" and len(writes[awb]) == 0 and len(all_replies) >= 1

            if ok:
                passed += 1
                per_action[gold_act]["passed"] += 1
                per_language[lang]["passed"] += 1
            else:
                failures.append(
                    {
                        "id": s["conversation_id"],
                        "gold_action": gold_act,
                        "language": lang,
                        "conv_status": conv.status,
                        "final_action": conv.final_action,
                        "writes": writes[awb],
                    }
                )

    await engine.dispose()

    summary = {
        "mode": mode,
        "total_conversations": total,
        "passed": passed,
        "overall_accuracy_pct": round((passed / total) * 100, 2) if total else 0.0,
        "pii_leaks": pii_leaks,
        "false_promise_violations": promise_violations,
        "stop_compliance_pct": round((stop_passed / stop_total) * 100, 2) if stop_total else 100.0,
        "rescued_count": rescued_count,
        "total_llm_cost_inr": round(total_cost_inr, 4),
        "avg_llm_cost_inr_per_rescue": round(total_cost_inr / rescued_count, 4) if rescued_count else 0.0,
        "per_action": {
            k: {**v, "accuracy_pct": round((v["passed"] / v["total"]) * 100, 2)}
            for k, v in sorted(per_action.items())
        },
        "per_language": {
            k: {**v, "accuracy_pct": round((v["passed"] / v["total"]) * 100, 2)}
            for k, v in sorted(per_language.items())
        },
        "sample_failures": failures[:10],
    }

    out_path = ROOT / "eval" / "eval_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["deterministic", "llm"], default="deterministic")
    args = parser.parse_args()
    res = asyncio.run(run_eval(args.mode))
    print(json.dumps(res, indent=2, ensure_ascii=False))
