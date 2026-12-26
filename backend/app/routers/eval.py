from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.orchestrator import process_customer_message, start_conversation
from app.schemas import (
    EvalMessageItem,
    EvalSendMessageRequest,
    EvalSendMessageResponse,
    EvalStartRequest,
    EvalStartResponse,
)
from app.tms_client import TmsClient, TmsError

router = APIRouter(prefix="/api/eval", tags=["eval"])
_tms_client = TmsClient()


def get_tms_client() -> TmsClient:
    return _tms_client


def _require_eval_enabled() -> None:
    if not get_settings().enable_eval_hooks:
        raise HTTPException(status_code=404, detail="Eval endpoints disabled")


@router.post("/conversations", response_model=EvalStartResponse)
async def eval_start_conversation(
    body: EvalStartRequest,
    db: AsyncSession = Depends(get_db),
    tms: TmsClient = Depends(get_tms_client),
):
    _require_eval_enabled()
    try:
        conv, texts = await start_conversation(
            db=db,
            awb=body.awb,
            tms_api_key=body.tms_api_key,
            tms_client=tms,
        )
    except TmsError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc
    return EvalStartResponse(
        conversation_id=conv.id,
        messages=[EvalMessageItem(text=t) for t in texts],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=EvalSendMessageResponse)
async def eval_send_message(
    conversation_id: str,
    body: EvalSendMessageRequest,
    db: AsyncSession = Depends(get_db),
    tms: TmsClient = Depends(get_tms_client),
):
    _require_eval_enabled()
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
    return EvalSendMessageResponse(
        messages=[EvalMessageItem(text=t) for t in texts]
    )
