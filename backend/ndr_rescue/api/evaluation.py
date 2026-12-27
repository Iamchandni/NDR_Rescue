from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from ndr_rescue.config import get_settings
from ndr_rescue.db import get_db
from ndr_rescue.messaging.templates import select_language
from ndr_rescue.models import (
    Conversation,
    ConversationMessage,
    ConversationState,
    ConversationStatus,
    CustomerOptOut,
    NdrEvent,
    OwnerMode,
)
from ndr_rescue.security import MessageCipher
from ndr_rescue.services.conversation_service import handle_customer_message, initial_message, store_message
from ndr_rescue.services.scheduler import schedule_first_reminder
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.credentials import load_api_key, store_tms_credential
from ndr_rescue.tms.factory import get_tms_adapter

router = APIRouter(prefix="/api/eval", tags=["evaluation"])
Db = Annotated[Session, Depends(get_db)]


class StartConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    awb: str = Field(min_length=1, max_length=160)
    tms_api_key: SecretStr = Field(min_length=1, max_length=512)


class CustomerMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=10000)


def _cipher() -> MessageCipher:
    try:
        return MessageCipher(get_settings().message_encryption_key.get_secret_value())
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Evaluation message encryption is not configured") from exc


def _require_tms():
    try:
        return get_tms_adapter()
    except (RuntimeError, OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="TMS adapter is not configured") from exc


@router.post("/conversations")
async def start_conversation(request: StartConversationRequest, session: Db) -> dict:
    adapter = _require_tms()
    api_key = request.tms_api_key.get_secret_value()
    tenant_id = adapter.tenant_for_api_key(api_key)
    ndr = await adapter.get_ndr_by_awb(api_key, request.awb)
    if ndr is None:
        raise HTTPException(status_code=404, detail="Shipment NDR not found in local mock TMS")
    cipher = _cipher()
    with session.begin():
        suppressed = session.scalar(
            select(CustomerOptOut.id).where(
                CustomerOptOut.tenant_id == tenant_id,
                CustomerOptOut.identity_hash == ndr.customer_identity_hash,
                CustomerOptOut.scope == "all_automated",
            )
        )
        if suppressed is not None:
            raise HTTPException(status_code=410, detail="Customer has opted out")
        event = session.scalar(
            select(NdrEvent).where(
                NdrEvent.tenant_id == tenant_id,
                NdrEvent.source_event_id == ndr.ndr_id,
            )
        )
        if event is None:
            attempted = datetime.fromisoformat(ndr.attempted_at.replace("Z", "+00:00"))
            event = NdrEvent(
                tenant_id=tenant_id,
                source_event_id=ndr.ndr_id,
                customer_identity_hash=ndr.customer_identity_hash,
                awb=ndr.awb,
                brand=ndr.brand,
                reason_code=ndr.reason_code,
                occurred_at=attempted,
                source_metadata={},
            )
            session.add(event)
            session.flush()
        conversation = session.scalar(
            select(Conversation).where(Conversation.ndr_event_id == event.id).with_for_update()
        )
        if conversation is None:
            conversation = Conversation(
                tenant_id=tenant_id,
                ndr_event_id=event.id,
                awb=ndr.awb,
                brand=ndr.brand,
                city=ndr.city,
                customer_identity_hash=ndr.customer_identity_hash,
                language=select_language(ndr.preferred_language, ndr.city),
                status=ConversationStatus.ACTIVE,
                owner_mode=OwnerMode.AI,
            )
            session.add(conversation)
            session.flush()
            session.add(
                ConversationState(
                    conversation_id=conversation.id,
                    state="active",
                    reason_code=ndr.reason_code,
                    collected_fields_ciphertext=cipher.encrypt(
                        "{}", associated_data=f"{tenant_id}:{conversation.id}:state".encode()
                    ),
                )
            )
            text = initial_message(conversation.language, ndr.reason_code)
            store_message(
                session,
                conversation=conversation,
                sender="ai",
                direction="outbound",
                text=text,
                status="sent",
            )
            schedule_first_reminder(
                session,
                conversation.id,
                datetime.now(timezone.utc) + timedelta(minutes=get_settings().reminder_delay_minutes),
            )
            append_timeline_event(
                session,
                tenant_id=tenant_id,
                awb=ndr.awb,
                event_type="evaluation_conversation_started",
                actor="system",
                payload={"reason": ndr.reason_code},
            )
        elif conversation.status == ConversationStatus.OPTED_OUT:
            raise HTTPException(status_code=410, detail="Customer has opted out")
        else:
            latest = session.scalar(
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation.id,
                    ConversationMessage.direction == "outbound",
                )
                .order_by(ConversationMessage.created_at.desc())
                .limit(1)
            )
            text = (
                cipher.decrypt(
                    latest.body_ciphertext,
                    associated_data=f"{tenant_id}:{conversation.id}:{latest.id}".encode(),
                )
                if latest and latest.body_ciphertext
                else initial_message(conversation.language, ndr.reason_code)
            )
        try:
            store_tms_credential(session, tenant_id, api_key, get_settings().tms_mode)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail="TMS key encryption is not configured") from exc
    return {"conversation_id": str(conversation.id), "messages": [{"text": text}]}


@router.post("/conversations/{conversation_id}/messages")
async def deliver_customer_message(
    conversation_id: UUID, request: CustomerMessageRequest, session: Db
) -> dict:
    adapter = _require_tms()
    settings = get_settings()
    try:
        timezone = ZoneInfo(settings.mock_tms_timezone)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(status_code=503, detail="Mock TMS timezone data unavailable") from exc
    with session.begin():
        conversation = session.scalar(
            select(Conversation).where(Conversation.id == conversation_id).with_for_update()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        try:
            api_key = load_api_key(session, conversation.tenant_id, settings.tms_mode)
        except (LookupError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail="Evaluation TMS credential unavailable") from exc
        if adapter.tenant_for_api_key(api_key) != conversation.tenant_id:
            raise HTTPException(status_code=403, detail="Evaluation credential tenant mismatch")
        reply = await handle_customer_message(
            session,
            conversation=conversation,
            text=request.text,
            adapter=adapter,
            api_key=api_key,
            today_in_tms_timezone=datetime.now(timezone).date(),
            now_in_tms_timezone=datetime.now(timezone),
        )
    return {"messages": [{"text": reply}]} if reply is not None else {"messages": []}
