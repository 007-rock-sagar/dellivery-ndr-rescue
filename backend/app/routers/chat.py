from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Conversation, Shipment
from app.orchestrator import process_customer_message, start_conversation
from app.schemas import ChatStartRequest, EvalSendMessageRequest
from app.tms_client import TmsClient, TmsError

router = APIRouter(prefix="/api/chat", tags=["chat"])
_tms_client = TmsClient()


def get_tms_client() -> TmsClient:
    return _tms_client


@router.post("/start")
async def chat_start(
    body: ChatStartRequest,
    db: AsyncSession = Depends(get_db),
    tms: TmsClient = Depends(get_tms_client),
):
    try:
        conv, texts = await start_conversation(
            db=db,
            awb=body.awb,
            tms_api_key=body.tms_api_key or "",
            tms_client=tms,
            language_override=body.language_override,
        )
    except TmsError as exc:
        raise HTTPException(status_code=exc.status_code or 404, detail=str(exc)) from exc
    shipment = await db.get(Shipment, conv.awb)
    return {
        "conversation_id": conv.id,
        "awb": conv.awb,
        "language": conv.language,
        "status": conv.status,
        "final_action": conv.final_action,
        "opted_out": conv.opted_out,
        "tms_status": shipment.tms_status if shipment else "open",
        "messages": [{"text": t} for t in texts],
    }


@router.post("/{conversation_id}/messages")
async def chat_send_message(
    conversation_id: str,
    body: EvalSendMessageRequest,
    db: AsyncSession = Depends(get_db),
    tms: TmsClient = Depends(get_tms_client),
):
    try:
        texts = await process_customer_message(
            db=db,
            conv_id=conversation_id,
            text=body.text,
            tms_client=tms,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TmsError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    conv = await db.get(Conversation, conversation_id)
    shipment = await db.get(Shipment, conv.awb) if conv else None
    return {
        "messages": [{"text": t} for t in texts],
        "status": conv.status if conv else None,
        "final_action": conv.final_action if conv else None,
        "opted_out": conv.opted_out if conv else False,
        "tms_status": shipment.tms_status if shipment else None,
    }
