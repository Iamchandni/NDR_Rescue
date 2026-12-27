from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ndr_rescue.config import get_settings
from ndr_rescue.messaging.templates import response_text
from ndr_rescue.models import (
    Conversation,
    ConversationState,
    ConversationStatus,
    NdrEvent,
    OwnerMode,
)
from ndr_rescue.security import MessageCipher
from ndr_rescue.services.conversation_service import initial_message, store_message
from ndr_rescue.services.scheduler import schedule_first_reminder
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.mock import MockTmsAdapter


async def ingest_all_pages(
    session: Session,
    *,
    adapter: MockTmsAdapter,
    api_key: str,
    tenant_id: str,
    now: datetime | None = None,
) -> int:
    """Poll to exhaustion, persist each event once, and enqueue initial outreach."""
    current = now or datetime.now(timezone.utc)
    settings = get_settings()
    cipher = MessageCipher(settings.message_encryption_key.get_secret_value())
    inserted = 0
    page = 1
    while True:
        records = await adapter.list_ndrs(api_key, page)
        if not records:
            break
        for record in records:
            event = session.scalar(
                select(NdrEvent).where(
                    NdrEvent.tenant_id == tenant_id,
                    NdrEvent.source_event_id == record.ndr_id,
                )
            )
            if event is None:
                occurred = datetime.fromisoformat(record.attempted_at.replace("Z", "+00:00"))
                event = NdrEvent(
                    tenant_id=tenant_id,
                    source_event_id=record.ndr_id,
                    customer_identity_hash=record.customer_identity_hash,
                    awb=record.awb,
                    brand=record.brand,
                    reason_code=record.reason_code,
                    occurred_at=occurred,
                    source_metadata={},
                )
                session.add(event)
                session.flush()
                append_timeline_event(
                    session,
                    tenant_id=tenant_id,
                    awb=record.awb,
                    event_type="ndr_ingested",
                    actor="poller",
                    payload={"reason": record.reason_code},
                )
                inserted += 1
            conversation = session.scalar(
                select(Conversation).where(Conversation.ndr_event_id == event.id)
            )
            if conversation is not None:
                continue
            conversation = Conversation(
                tenant_id=tenant_id,
                ndr_event_id=event.id,
                awb=record.awb,
                brand=record.brand,
                city=record.city,
                customer_identity_hash=record.customer_identity_hash,
                language=record.preferred_language,
                status=ConversationStatus.OUTREACH_PENDING,
                owner_mode=OwnerMode.AI,
            )
            session.add(conversation)
            session.flush()
            session.add(
                ConversationState(
                    conversation_id=conversation.id,
                    state="active",
                    reason_code=record.reason_code,
                    collected_fields_ciphertext=cipher.encrypt(
                        "{}", associated_data=f"{tenant_id}:{conversation.id}:state".encode()
                    ),
                )
            )
            initial = initial_message(conversation.language, record.reason_code)
            store_message(
                session,
                conversation=conversation,
                sender="ai",
                direction="outbound",
                text=initial,
                status="queued",
                idempotency_key=f"initial:{conversation.id}",
            )
            if settings.reminder_delay_minutes is not None:
                schedule_first_reminder(
                    session,
                    conversation.id,
                    current + timedelta(minutes=settings.reminder_delay_minutes),
                )
            append_timeline_event(
                session,
                tenant_id=tenant_id,
                awb=record.awb,
                event_type="conversation_created",
                actor="system",
                payload={},
            )
        page += 1
    return inserted
