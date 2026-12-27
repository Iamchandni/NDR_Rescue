from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ndr_rescue.config import get_settings
from ndr_rescue.messaging.templates import select_language
from ndr_rescue.models import (
    Conversation,
    ConversationState,
    ConversationStatus,
    CustomerOptOut,
    NdrEvent,
    OwnerMode,
    TmsPollCursor,
)
from ndr_rescue.security import MessageCipher
from ndr_rescue.services.conversation_service import initial_message, store_message
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.ports import TmsPort
from ndr_rescue.tms.transport import TmsHttpError, TmsTransportError, TmsUncertainWriteError


async def ingest_all_pages(
    session: Session,
    *,
    adapter: TmsPort,
    api_key: str,
    tenant_id: str,
    now: datetime | None = None,
) -> int:
    """Poll to exhaustion, persist each event once, and enqueue initial outreach."""
    current = now or datetime.now(timezone.utc)
    settings = get_settings()
    cipher = MessageCipher(settings.message_encryption_key.get_secret_value())
    inserted = 0
    cursor = session.scalar(
        select(TmsPollCursor).where(TmsPollCursor.tenant_id == tenant_id).with_for_update()
    )
    if cursor is None:
        cursor = TmsPollCursor(tenant_id=tenant_id, next_page=1)
        session.add(cursor)
        session.flush()
    page = cursor.next_page
    while True:
        try:
            records = await adapter.list_ndrs(api_key, page)
        except (TmsHttpError, TmsTransportError, TmsUncertainWriteError):
            # Commit already ingested pages and resume this page next poll cycle.
            break
        if not records:
            cursor.next_page = 1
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
            suppressed = session.scalar(
                select(CustomerOptOut.id).where(
                    CustomerOptOut.tenant_id == tenant_id,
                    CustomerOptOut.identity_hash == record.customer_identity_hash,
                    CustomerOptOut.scope == "all_automated",
                )
            )
            if suppressed is not None:
                continue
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
                language=select_language(record.preferred_language, record.city),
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
            append_timeline_event(
                session,
                tenant_id=tenant_id,
                awb=record.awb,
                event_type="conversation_created",
                actor="system",
                payload={},
            )
        page += 1
        cursor.next_page = page if len(records) == 50 else 1
        if len(records) < 50:
            break
    return inserted
