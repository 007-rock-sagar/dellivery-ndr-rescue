from typing import Any, Optional
from pydantic import BaseModel, Field


class EvalStartRequest(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessageItem(BaseModel):
    text: str


class EvalStartResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessageItem]


class EvalSendMessageRequest(BaseModel):
    text: str


class EvalSendMessageResponse(BaseModel):
    messages: list[EvalMessageItem]


class ChatStartRequest(BaseModel):
    awb: str
    tms_api_key: Optional[str] = None
    language_override: Optional[str] = None


class OpsReplyRequest(BaseModel):
    text: str


class OpsTakeoverRequest(BaseModel):
    human_takeover: bool


class OpsOverrideActionRequest(BaseModel):
    action: str  # reattempt | address_update | prepaid | rto | opt_out
    payload: dict[str, Any] = Field(default_factory=dict)


class BrandConfigUpdate(BaseModel):
    tone: Optional[str] = None
    allowed_actions: Optional[list[str]] = None
    allowed_languages: Optional[list[str]] = None
    allow_cod_to_prepaid: Optional[bool] = None
