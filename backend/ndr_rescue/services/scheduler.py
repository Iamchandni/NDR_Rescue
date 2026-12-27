from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ndr_rescue.models import (
    Conversation,
    ConversationMessage,
    ConversationStatus,
    CustomerOptOut,
    ScheduledJob,
)

REMINDER_KIND = "first_no_response_reminder"
DESK_ESCALATION_KIND = "desk_escalation_after_reminder"


def schedule_first_reminder(
    session: Session, conversation_id: UUID, due_at: datetime
) -> ScheduledJob:
    conversation = session.scalar(
        select(Conversation).where(Conversation.id == conversation_id).with_for_update()
    )
    if conversation is None:
        raise LookupError("Conversation not found")
    if conversation.status == ConversationStatus.OPTED_OUT or _is_suppressed(session, conversation):
        raise PermissionError("Opted-out customers cannot be scheduled")
    existing = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.conversation_id == conversation_id,
            ScheduledJob.kind == REMINDER_KIND,
        )
    )
    if existing is not None:
        return existing
    job = ScheduledJob(
        conversation_id=conversation_id,
        kind=REMINDER_KIND,
        due_at=due_at,
        state="pending",
    )
    session.add(job)
    session.flush()
    return job


def schedule_desk_escalation(
    session: Session, conversation_id: UUID, due_at: datetime
) -> ScheduledJob:
    existing = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.conversation_id == conversation_id,
            ScheduledJob.kind == DESK_ESCALATION_KIND,
        )
    )
    if existing is not None:
        return existing
    job = ScheduledJob(
        conversation_id=conversation_id,
        kind=DESK_ESCALATION_KIND,
        due_at=due_at,
        state="pending",
    )
    session.add(job)
    session.flush()
    return job


def claim_due_job(
    session: Session,
    worker_id: str,
    *,
    now: datetime | None = None,
    lease_seconds: int = 30,
) -> ScheduledJob | None:
    current = now or datetime.now(timezone.utc)
    candidate = session.execute(
        select(ScheduledJob.id, ScheduledJob.conversation_id)
        .where(ScheduledJob.state == "pending", ScheduledJob.due_at <= current)
        .order_by(ScheduledJob.due_at, ScheduledJob.created_at)
        .limit(1)
    ).first()
    if candidate is None:
        return None
    conversation = session.scalar(
        select(Conversation)
        .where(Conversation.id == candidate.conversation_id)
        .with_for_update()
    )
    job = session.scalar(
        select(ScheduledJob)
        .where(ScheduledJob.id == candidate.id)
        .with_for_update(skip_locked=True)
    )
    if job is None or job.state != "pending":
        return None
    if conversation is None or conversation.status == ConversationStatus.OPTED_OUT or _is_suppressed(
        session, conversation
    ):
        job.state = "canceled"
        job.canceled_at = current
        return None
    job.state = "claimed"
    job.claimed_until = current + timedelta(seconds=lease_seconds)
    job.attempt_count += 1
    return job


def cancel_pending_jobs(session: Session, conversation_id: UUID, now: datetime | None = None) -> int:
    current = now or datetime.now(timezone.utc)
    result = session.execute(
        update(ScheduledJob)
        .where(
            ScheduledJob.conversation_id == conversation_id,
            ScheduledJob.state.in_(("pending", "claimed")),
        )
        .values(state="canceled", canceled_at=current, claimed_until=None)
    )
    return int(result.rowcount or 0)


def finish_job(session: Session, job_id: UUID, state: str) -> None:
    if state not in {"completed", "failed"}:
        raise ValueError("Job terminal state must be completed or failed")
    job = session.scalar(select(ScheduledJob).where(ScheduledJob.id == job_id).with_for_update())
    if job is None or job.state != "claimed":
        raise LookupError("Claimed scheduled job not found")
    job.state = state
    job.claimed_until = None


def queue_claimed_reminder(session: Session, job_id: UUID) -> bool:
    """Queue at most one reminder, and only when no customer reply has arrived."""
    conversation_id = session.scalar(
        select(ScheduledJob.conversation_id).where(ScheduledJob.id == job_id)
    )
    if conversation_id is None:
        raise LookupError("Claimed reminder job not found")
    conversation = session.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .with_for_update()
    )
    job = session.scalar(
        select(ScheduledJob).where(ScheduledJob.id == job_id).with_for_update()
    )
    if job is None or job.state != "claimed" or job.kind != REMINDER_KIND:
        raise LookupError("Claimed reminder job not found")
    if conversation is None or conversation.owner_mode.value != "ai":
        job.state = "completed"
        job.claimed_until = None
        return False
    inbound_count = session.scalar(
        select(func.count())
        .select_from(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.direction == "inbound",
        )
    )
    if inbound_count:
        job.state = "completed"
        job.claimed_until = None
        return False
    from ndr_rescue.messaging.templates import response_text
    from ndr_rescue.models import ConversationState
    from ndr_rescue.services.conversation_service import _load_fields, _save_fields, store_message
    from ndr_rescue.services.timeline import append_timeline_event

    state = session.scalar(
        select(ConversationState)
        .where(ConversationState.conversation_id == conversation.id)
        .with_for_update()
    )
    if state is not None:
        fields = _load_fields(state, conversation)
        if fields.get("reminder_count", 0) >= 1:
            job.state = "completed"
            job.claimed_until = None
            return False
        fields["reminder_count"] = 1
        _save_fields(session, state, conversation, fields)
    reminder_text = response_text(conversation.language, "send_single_reminder")
    store_message(
        session,
        conversation=conversation,
        sender="ai",
        direction="outbound",
        text=reminder_text,
        status="queued",
        idempotency_key=f"reminder:{conversation.id}",
    )
    append_timeline_event(
        session,
        tenant_id=conversation.tenant_id,
        awb=conversation.awb,
        event_type="single_reminder_queued",
        actor="scheduler",
        payload={},
    )
    job.state = "completed"
    job.claimed_until = None
    return True


def escalate_claimed_job(session: Session, job_id: UUID, now: datetime | None = None) -> bool:
    current = now or datetime.now(timezone.utc)
    job = session.scalar(select(ScheduledJob).where(ScheduledJob.id == job_id).with_for_update())
    if job is None or job.state != "claimed" or job.kind != DESK_ESCALATION_KIND:
        raise LookupError("Claimed desk escalation job not found")
    conversation = session.scalar(
        select(Conversation).where(Conversation.id == job.conversation_id).with_for_update()
    )
    job.state = "completed"
    job.claimed_until = None
    if (
        conversation is None
        or conversation.owner_mode.value != "ai"
        or conversation.status == ConversationStatus.OPTED_OUT
        or _is_suppressed(session, conversation)
    ):
        return False
    inbound_count = session.scalar(
        select(func.count())
        .select_from(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.direction == "inbound",
        )
    )
    if inbound_count:
        return False
    from ndr_rescue.models import OwnerMode
    from ndr_rescue.services.timeline import append_timeline_event

    conversation.status = ConversationStatus.ESCALATED
    conversation.owner_mode = OwnerMode.PAUSED
    append_timeline_event(
        session,
        tenant_id=conversation.tenant_id,
        awb=conversation.awb,
        event_type="escalated_after_single_reminder",
        actor="scheduler",
        payload={},
    )
    return True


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
