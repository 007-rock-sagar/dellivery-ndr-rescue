from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.orchestrator import process_customer_message, start_conversation
from app.schemas import ChatStartRequest, EvalSendMessageRequest
from app.tms_client import TmsClient, TmsError

router = APIRouter(prefix="/api/chat", tags=["chat"])
_tms_client = TmsClient()


@router.post("/start")
async def chat_start(body: ChatStartRequest, db: AsyncSession = Depends(get_db)):
    try:
        conv, texts = await start_conversation(
            db=db,
            awb=body.awb,
            tms_api_key=body.tms_api_key or "",
            tms_client=_tms_client,
            language_override=body.language_override,
        )
    except TmsError as exc:
        raise HTTPException(status_code=exc.status_code or 404, detail=str(exc)) from exc
    return {
        "conversation_id": conv.id,
        "awb": conv.awb,
        "language": conv.language,
        "messages": [{"text": t} for t in texts],
    }


@router.post("/{conversation_id}/messages")
async def chat_send_message(
    conversation_id: str,
    body: EvalSendMessageRequest,
    db: AsyncSession = Depends(get_db),
):
    try:
        texts = await process_customer_message(
            db=db,
            conv_id=conversation_id,
            text=body.text,
            tms_client=_tms_client,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TmsError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    return {"messages": [{"text": t} for t in texts]}
