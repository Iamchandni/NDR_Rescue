from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ndr_rescue.models import (
    Conversation,
    ConversationMessage,
    CustomerOptOut,
    OwnerMode,
)


class OutboundNotAllowed(PermissionError):
    pass


def enqueue_outbound(
    session: Session,
    *,
    conversation_id: UUID,
    tenant_id: str,
    sender: str,
    text_ciphertext: bytes,
    idempotency_key: str,
    message_id: UUID,
) -> ConversationMessage:
    conversation = session.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id, Conversation.tenant_id == tenant_id)
        .with_for_update()
    )
    if conversation is None:
        raise LookupError("Conversation not found")
    expected_mode = OwnerMode.AI if sender == "ai" else OwnerMode.HUMAN
    if conversation.owner_mode != expected_mode:
        raise OutboundNotAllowed("Conversation is not owned by this sender")
    if conversation.status.value == "opted_out" or _is_suppressed(session, conversation):
        raise OutboundNotAllowed("Customer is opted out")
    message = ConversationMessage(
        id=message_id,
        conversation_id=conversation_id,
        direction="outbound",
        sender=sender,
        body_ciphertext=text_ciphertext,
        idempotency_key=idempotency_key,
        status="queued",
    )
    session.add(message)
    session.flush()
    return message


def claim_next_outbound(
    session: Session,
    worker_id: str,
    *,
    now: datetime | None = None,
    lease_seconds: int = 30,
) -> ConversationMessage | None:
    current = now or datetime.now(timezone.utc)
    candidate = session.execute(
        select(ConversationMessage.id, ConversationMessage.conversation_id)
        .where(ConversationMessage.direction == "outbound", ConversationMessage.status == "queued")
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
        .limit(1)
    ).first()
    if candidate is None:
        return None
    conversation = session.scalar(
        select(Conversation)
        .where(Conversation.id == candidate.conversation_id)
        .with_for_update()
    )
    message = session.scalar(
        select(ConversationMessage)
        .where(ConversationMessage.id == candidate.id)
        .with_for_update(skip_locked=True)
    )
    if message is None or message.status != "queued":
        return None
    if conversation is None or conversation.status.value == "opted_out" or _is_suppressed(session, conversation):
        message.status = "cancelled"
        message.lease_owner = None
        message.lease_until = None
        return None
    expected = OwnerMode.AI if message.sender == "ai" else OwnerMode.HUMAN
    if conversation.owner_mode != expected:
        message.status = "cancelled"
        message.lease_owner = None
        message.lease_until = None
        return None
    message.status = "sending"
    message.attempt_count += 1
    message.lease_owner = worker_id
    message.lease_until = current + timedelta(seconds=lease_seconds)
    return message


def mark_message_sent(
    session: Session,
    message_id: UUID,
    channel_message_id: str,
    *,
    now: datetime | None = None,
) -> None:
    message = session.scalar(
        select(ConversationMessage).where(ConversationMessage.id == message_id).with_for_update()
    )
    if message is None or message.status != "sending":
        raise LookupError("Outbound message claim not found")
    message.status = "sent"
    message.sent_at = now or datetime.now(timezone.utc)
    message.channel_message_id = channel_message_id
    message.lease_owner = None
    message.lease_until = None
    if message.idempotency_key and message.idempotency_key.startswith(("initial:", "reminder:")):
        from ndr_rescue.config import get_settings
        from ndr_rescue.services.scheduler import schedule_desk_escalation, schedule_first_reminder

        settings = get_settings()
        if message.idempotency_key.startswith("initial:"):
            schedule_first_reminder(
                session,
                message.conversation_id,
                message.sent_at + timedelta(minutes=settings.reminder_delay_minutes),
            )
        else:
            schedule_desk_escalation(
                session,
                message.conversation_id,
                message.sent_at + timedelta(minutes=settings.desk_escalation_delay_minutes),
            )


def cancel_pending_outbound(session: Session, conversation_id: UUID) -> int:
    result = session.execute(
        update(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.direction == "outbound",
            ConversationMessage.status == "queued",
        )
        .values(status="cancelled")
    )
    return int(result.rowcount or 0)


def cancel_queued_reminder(session: Session, conversation_id: UUID) -> int:
    result = session.execute(
        update(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.direction == "outbound",
            ConversationMessage.status == "queued",
            ConversationMessage.idempotency_key.like("reminder:%"),
        )
        .values(status="cancelled")
    )
    return int(result.rowcount or 0)


def _is_suppressed(session: Session, conversation: Conversation) -> bool:
    if not conversation.customer_identity_hash:
        return False
    return (
        session.scalar(
            select(CustomerOptOut.id).where(
                CustomerOptOut.tenant_id == conversation.tenant_id,
                CustomerOptOut.identity_hash == conversation.customer_identity_hash,
            )
        )
        is not None
    )
