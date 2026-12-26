from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Shipment(Base):
    __tablename__ = "shipments"

    awb = Column(String(64), primary_key=True)
    ndr_id = Column(String(64), index=True, nullable=False)
    brand = Column(String(128), index=True, nullable=False)
    reason_code = Column(String(64), index=True, nullable=False)
    courier_remark = Column(String(256), default="")
    attempt_no = Column(Integer, default=1)
    attempted_at = Column(String(64), default="")
    payment_mode = Column(String(32), default="COD")
    cod_amount = Column(Float, default=0.0)
    customer_name_enc = Column(Text, default="")
    customer_phone_enc = Column(Text, default="")
    address_json_enc = Column(Text, default="{}")
    items_json = Column(Text, default="[]")
    tms_status = Column(String(64), default="open")
    tms_api_key_hash = Column(String(64), index=True, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    conversations = relationship("Conversation", back_populates="shipment")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String(64), primary_key=True)
    awb = Column(String(64), ForeignKey("shipments.awb"), index=True, nullable=False)
    language = Column(String(32), default="en")
    status = Column(String(32), index=True, default="active")
    pending_action_json = Column(Text, nullable=True)
    final_action = Column(String(64), nullable=True)
    reminder_sent = Column(Boolean, default=False)
    human_takeover = Column(Boolean, default=False)
    opted_out = Column(Boolean, default=False)
    tms_api_key_enc = Column(Text, nullable=True)
    tms_api_key_hash = Column(String(64), index=True, default="")
    llm_tokens_in = Column(Integer, default=0)
    llm_tokens_out = Column(Integer, default=0)
    llm_cost_inr = Column(Float, default=0.0)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    shipment = relationship("Shipment", back_populates="conversations")
    messages = relationship(
        "Message", back_populates="conversation", order_by="Message.id"
    )


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(
        String(64), ForeignKey("conversations.id"), index=True, nullable=False
    )
    sender = Column(String(32), nullable=False)  # customer | agent | ops | system
    text = Column(Text, nullable=False)
    masked_prompt_preview = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    conversation = relationship("Conversation", back_populates="messages")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    awb = Column(String(64), index=True, nullable=False)
    conversation_id = Column(String(64), index=True, nullable=True)
    event_type = Column(String(64), index=True, nullable=False)
    payload_json = Column(Text, default="{}")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class TmsWriteIntent(Base):
    __tablename__ = "tms_write_intents"

    idempotency_key = Column(String(128), primary_key=True)
    awb = Column(String(64), index=True, nullable=False)
    tms_api_key_hash = Column(String(64), index=True, default="")
    endpoint = Column(String(128), nullable=False)
    payload_json = Column(Text, nullable=False)
    status = Column(String(32), default="pending")  # pending | succeeded | failed_permanent
    response_json = Column(Text, nullable=True)
    attempts = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class BrandConfig(Base):
    __tablename__ = "brand_configs"

    brand = Column(String(128), primary_key=True)
    tone = Column(String(64), default="warm, helpful, concise")
    allowed_actions_json = Column(
        Text,
        default='["reattempt", "address_update", "prepaid", "rto"]',
    )
    allowed_languages_json = Column(
        Text,
        default='["en", "hinglish", "hi", "ta"]',
    )
    allow_cod_to_prepaid = Column(Boolean, default=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
