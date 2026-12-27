import uuid
import json
import statistics
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ndr_rescue.config import get_settings
from ndr_rescue.db import get_engine
from ndr_rescue.models import (
    Conversation,
    ConversationMessage,
    ConversationStatus,
    CustomerOptOut,
    HumanAgentAssignment,
    NdrEvent,
    OwnerMode,
    ShipmentOutcome,
    ShipmentTimelineEvent,
    TmsOperation,
)
from ndr_rescue.security import MessageCipher, Principal, require_roles
from ndr_rescue.services.outbox import OutboundNotAllowed, enqueue_outbound
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.factory import get_tms_adapter
from ndr_rescue.tms.credentials import store_mock_credential

router = APIRouter(prefix="/api/ops", tags=["operations"])
OpsUser = Annotated[Principal, Depends(require_roles("ops_agent", "ops_admin"))]
AdminUser = Annotated[Principal, Depends(require_roles("ops_admin"))]


def get_ops_db(
    _: Annotated[Principal, Depends(require_roles("ops_agent", "ops_admin"))],
):
    with sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)() as session:
        yield session


def get_admin_db(_: Annotated[Principal, Depends(require_roles("ops_admin"))]):
    with sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)() as session:
        yield session


Db = Annotated[Session, Depends(get_ops_db)]
AdminDb = Annotated[Session, Depends(get_admin_db)]


class AssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=200)


class ManualMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)


class PauseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paused: bool


class TmsCredentialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: SecretStr = Field(min_length=1, max_length=512)


def _get_conversation(session: Session, tenant_id: str, conversation_id: uuid.UUID) -> Conversation:
    conversation = session.scalar(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == conversation_id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def _cipher() -> MessageCipher:
    try:
        return MessageCipher(get_settings().message_encryption_key.get_secret_value())
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Encrypted message storage is not configured",
        ) from exc


@router.get("/inbox")
def inbox(
    session: Db,
    principal: OpsUser,
    brand: str | None = None,
    city: str | None = None,
    reason: str | None = None,
    language: str | None = None,
    conversation_status: str | None = Query(default=None, alias="status"),
    needs_human: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    query = (
        select(Conversation, NdrEvent.reason_code)
        .join(NdrEvent, NdrEvent.id == Conversation.ndr_event_id)
        .where(Conversation.tenant_id == principal.tenant_id)
    )
    if brand:
        query = query.where(Conversation.brand == brand)
    if city:
        query = query.where(Conversation.city == city)
    if reason:
        query = query.where(NdrEvent.reason_code == reason)
    if language:
        query = query.where(Conversation.language == language)
    if conversation_status:
        query = query.where(Conversation.status == conversation_status)
    if needs_human is True:
        query = query.where(
            (Conversation.owner_mode.in_((OwnerMode.HUMAN, OwnerMode.PAUSED)))
            | (Conversation.status == ConversationStatus.ESCALATED)
        )
    elif needs_human is False:
        query = query.where(
            Conversation.owner_mode == OwnerMode.AI,
            Conversation.status != ConversationStatus.ESCALATED,
        )
    rows = session.execute(
        query.order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)
    ).all()
    return {
        "items": [
            {
                "conversation_id": str(conversation.id),
                "awb": conversation.awb,
                "brand": conversation.brand,
                "city": conversation.city,
                "reason": reason_code,
                "language": conversation.language,
                "status": conversation.status.value,
                "owner_mode": conversation.owner_mode.value,
                "assigned_agent_id": conversation.assigned_agent_id,
                "updated_at": conversation.updated_at,
            }
            for conversation, reason_code in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.get("/conversations/{conversation_id}")
def conversation_detail(conversation_id: uuid.UUID, session: Db, principal: OpsUser) -> dict:
    conversation = _get_conversation(session, principal.tenant_id, conversation_id)
    ndr = session.get(NdrEvent, conversation.ndr_event_id)
    messages = session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    cipher = _cipher() if messages else None
    rendered_messages = []
    for message in messages:
        body = None
        if message.body_ciphertext is not None and cipher is not None:
            body = cipher.decrypt(
                message.body_ciphertext,
                associated_data=f"{principal.tenant_id}:{conversation.id}:{message.id}".encode(),
            )
        rendered_messages.append(
            {
                "id": str(message.id),
                "direction": message.direction,
                "sender": message.sender,
                "text": body,
                "status": message.status,
                "created_at": message.created_at,
            }
        )
    timeline = session.scalars(
        select(ShipmentTimelineEvent)
        .where(
            ShipmentTimelineEvent.tenant_id == principal.tenant_id,
            ShipmentTimelineEvent.awb == conversation.awb,
        )
        .order_by(ShipmentTimelineEvent.sequence)
    ).all()
    outcome = session.scalar(
        select(ShipmentOutcome).where(ShipmentOutcome.conversation_id == conversation.id)
    )
    outcome_details = None
    if outcome and outcome.details_ciphertext:
        outcome_details = json.loads(
            _cipher().decrypt(
                outcome.details_ciphertext,
                associated_data=f"{principal.tenant_id}:{conversation.id}:outcome".encode(),
            )
        )
    operations = session.scalars(
        select(TmsOperation)
        .where(TmsOperation.conversation_id == conversation.id)
        .order_by(TmsOperation.created_at)
    ).all()
    return {
        "conversation": {
            "conversation_id": str(conversation.id),
            "awb": conversation.awb,
            "brand": conversation.brand,
            "city": conversation.city,
            "reason": ndr.reason_code if ndr else None,
            "status": conversation.status.value,
            "owner_mode": conversation.owner_mode.value,
            "language": conversation.language,
            "assigned_agent_id": conversation.assigned_agent_id,
        },
        "messages": rendered_messages,
        "outcome": (
            {"action": outcome.outcome, "details": outcome_details, "verified_at": outcome.verified_at}
            if outcome
            else None
        ),
        "operations": [
            {
                "operation_type": operation.operation_type,
                "state": operation.state.value,
                "tms_reference": operation.tms_reference,
                "metadata": operation.response_metadata,
                "error_code": operation.error_code,
            }
            for operation in operations
        ],
        "timeline": [
            {
                "sequence": event.sequence,
                "type": event.event_type,
                "actor": event.actor,
                "payload": event.payload,
                "created_at": event.created_at,
            }
            for event in timeline
        ],
    }


@router.post("/conversations/{conversation_id}/assignment")
def assign_conversation(
    conversation_id: uuid.UUID,
    request: AssignmentRequest,
    session: AdminDb,
    principal: AdminUser,
) -> dict:
    with session.begin():
        conversation = session.scalar(
            select(Conversation)
            .where(
                Conversation.tenant_id == principal.tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        active = session.scalars(
            select(HumanAgentAssignment)
            .where(
                HumanAgentAssignment.conversation_id == conversation_id,
                HumanAgentAssignment.released_at.is_(None),
            )
            .with_for_update()
        ).all()
        for assignment in active:
            assignment.released_at = datetime.now(timezone.utc)
        session.add(
            HumanAgentAssignment(
                conversation_id=conversation_id,
                agent_id=request.agent_id,
                reason=request.reason,
            )
        )
        conversation.assigned_agent_id = request.agent_id
        conversation.owner_mode = OwnerMode.HUMAN
        append_timeline_event(
            session,
            tenant_id=principal.tenant_id,
            awb=conversation.awb,
            event_type="assigned_to_human",
            actor=principal.subject,
            payload={"agent_id": request.agent_id},
        )
    return {"assigned_agent_id": request.agent_id, "owner_mode": OwnerMode.HUMAN.value}


@router.post("/conversations/{conversation_id}/takeover")
def take_over(conversation_id: uuid.UUID, session: Db, principal: OpsUser) -> dict:
    with session.begin():
        conversation = session.scalar(
            select(Conversation)
            .where(
                Conversation.tenant_id == principal.tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        active = session.scalar(
            select(HumanAgentAssignment).where(
                HumanAgentAssignment.conversation_id == conversation_id,
                HumanAgentAssignment.released_at.is_(None),
            )
        )
        if active and active.agent_id != principal.subject and principal.role != "ops_admin":
            raise HTTPException(status_code=409, detail="Conversation is assigned to another agent")
        if active is None:
            session.add(
                HumanAgentAssignment(
                    conversation_id=conversation_id,
                    agent_id=principal.subject,
                    reason="manual_takeover",
                )
            )
        conversation.assigned_agent_id = principal.subject
        conversation.owner_mode = OwnerMode.HUMAN
        append_timeline_event(
            session,
            tenant_id=principal.tenant_id,
            awb=conversation.awb,
            event_type="human_takeover",
            actor=principal.subject,
            payload={},
        )
    return {"owner_mode": OwnerMode.HUMAN.value, "assigned_agent_id": principal.subject}


@router.post("/conversations/{conversation_id}/ai-control")
def ai_control(
    conversation_id: uuid.UUID,
    request: PauseRequest,
    session: Db,
    principal: OpsUser,
) -> dict:
    with session.begin():
        conversation = session.scalar(
            select(Conversation)
            .where(
                Conversation.tenant_id == principal.tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if request.paused:
            conversation.owner_mode = OwnerMode.PAUSED
        else:
            active = session.scalar(
                select(HumanAgentAssignment.id).where(
                    HumanAgentAssignment.conversation_id == conversation_id,
                    HumanAgentAssignment.released_at.is_(None),
                )
            )
            if active and principal.role != "ops_admin":
                raise HTTPException(status_code=409, detail="Release human assignment before resuming AI")
            if active:
                session.execute(
                    select(HumanAgentAssignment)
                    .where(HumanAgentAssignment.id == active)
                    .with_for_update()
                )
                assignment = session.get(HumanAgentAssignment, active)
                assignment.released_at = datetime.now(timezone.utc)
            conversation.assigned_agent_id = None
            conversation.owner_mode = OwnerMode.AI
        append_timeline_event(
            session,
            tenant_id=principal.tenant_id,
            awb=conversation.awb,
            event_type="ai_paused" if request.paused else "ai_resumed",
            actor=principal.subject,
            payload={},
        )
    return {"owner_mode": conversation.owner_mode.value}


@router.post("/conversations/{conversation_id}/release")
def release_takeover(conversation_id: uuid.UUID, session: Db, principal: OpsUser) -> dict:
    with session.begin():
        conversation = session.scalar(
            select(Conversation)
            .where(
                Conversation.tenant_id == principal.tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation.assigned_agent_id != principal.subject and principal.role != "ops_admin":
            raise HTTPException(status_code=403, detail="Only the assigned agent or admin can release")
        assignment = session.scalar(
            select(HumanAgentAssignment)
            .where(
                HumanAgentAssignment.conversation_id == conversation_id,
                HumanAgentAssignment.released_at.is_(None),
            )
            .with_for_update()
        )
        if assignment:
            assignment.released_at = datetime.now(timezone.utc)
        conversation.assigned_agent_id = None
        conversation.owner_mode = OwnerMode.AI
        append_timeline_event(
            session,
            tenant_id=principal.tenant_id,
            awb=conversation.awb,
            event_type="human_takeover_released",
            actor=principal.subject,
            payload={},
        )
    return {"owner_mode": OwnerMode.AI.value}


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_202_ACCEPTED)
def manual_message(
    conversation_id: uuid.UUID,
    request: ManualMessageRequest,
    session: Db,
    principal: OpsUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    if not idempotency_key or len(idempotency_key) > 200:
        raise HTTPException(status_code=400, detail="A stable Idempotency-Key header is required")
    cipher = _cipher()
    message_id = uuid.uuid4()
    with session.begin():
        conversation = session.scalar(
            select(Conversation)
            .where(
                Conversation.tenant_id == principal.tenant_id,
                Conversation.id == conversation_id,
            )
            .with_for_update()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation.owner_mode != OwnerMode.HUMAN or (
            conversation.assigned_agent_id != principal.subject and principal.role != "ops_admin"
        ):
            raise HTTPException(status_code=409, detail="Take over this conversation before messaging")
        associated_data = f"{principal.tenant_id}:{conversation.id}:{message_id}".encode()
        encrypted = cipher.encrypt(request.text, associated_data=associated_data)
        try:
            message = enqueue_outbound(
                session,
                conversation_id=conversation.id,
                tenant_id=principal.tenant_id,
                sender="human",
                text_ciphertext=encrypted,
                idempotency_key=idempotency_key,
                message_id=message_id,
            )
        except OutboundNotAllowed as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        append_timeline_event(
            session,
            tenant_id=principal.tenant_id,
            awb=conversation.awb,
            event_type="manual_message_queued",
            actor=principal.subject,
            payload={"message_id": str(message.id)},
        )
    return {"message_id": str(message_id), "status": "queued"}


@router.get("/metrics")
def metrics(session: Db, principal: OpsUser) -> dict:
    conversations = session.scalars(
        select(Conversation).where(Conversation.tenant_id == principal.tenant_id)
    ).all()
    outcomes = session.scalars(
        select(ShipmentOutcome)
        .join(Conversation, Conversation.id == ShipmentOutcome.conversation_id)
        .where(Conversation.tenant_id == principal.tenant_id)
    ).all()
    resolution_times = [
        (item.resolved_at - item.created_at).total_seconds() / 60
        for item in conversations
        if item.resolved_at is not None
    ]
    on_time = 0
    contacted = 0
    for conversation in conversations:
        event = session.get(NdrEvent, conversation.ndr_event_id)
        first_sent = session.scalar(
            select(ConversationMessage.sent_at)
            .where(
                ConversationMessage.conversation_id == conversation.id,
                ConversationMessage.direction == "outbound",
                ConversationMessage.sent_at.is_not(None),
            )
            .order_by(ConversationMessage.sent_at)
            .limit(1)
        )
        if event and first_sent:
            contacted += 1
            elapsed = (first_sent - event.occurred_at).total_seconds()
            on_time += int(0 <= elapsed <= 30 * 60)
    rescued_count = sum(
        item.verified_at is not None and item.outcome in {"reattempt", "address_update", "prepaid"}
        for item in outcomes
    )
    message_count = session.scalar(
        select(func.count())
        .select_from(ConversationMessage)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(Conversation.tenant_id == principal.tenant_id, ConversationMessage.direction == "outbound")
    ) or 0
    inbound_count = session.scalar(
        select(func.count())
        .select_from(ConversationMessage)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(Conversation.tenant_id == principal.tenant_id, ConversationMessage.direction == "inbound")
    ) or 0
    settings = get_settings()
    llm_cost_per_rescue = (
        inbound_count * settings.llm_cost_per_request_inr / rescued_count if rescued_count else None
    )
    channel_cost_per_rescue = (
        message_count * settings.channel_cost_per_message_inr / rescued_count if rescued_count else None
    )
    return {
        "conversation_count": len(conversations),
        "contacted": contacted,
        "contacted_within_30m": on_time,
        "contact_sla_denominator": len(conversations),
        "resolved_count": sum(item.status == ConversationStatus.RESOLVED for item in conversations),
        "escalated_count": sum(item.status == ConversationStatus.ESCALATED for item in conversations),
        "verified_outcomes": sum(item.verified_at is not None for item in outcomes),
        "rescued_count": rescued_count,
        "rescued_percentage": rescued_count / len(conversations) if conversations else None,
        "rto_outcomes": sum(item.outcome == "rto" for item in outcomes),
        "reattempt_outcomes": sum(item.outcome == "reattempt" for item in outcomes),
        "rto_rate": None,
        "reattempt_success_rate": None,
        "llm_cost_inr_per_rescued": llm_cost_per_rescue,
        "channel_cost_inr_per_rescued": channel_cost_per_rescue,
        "cost_per_rescued_inr": (
            llm_cost_per_rescue + channel_cost_per_rescue
            if llm_cost_per_rescue is not None and channel_cost_per_rescue is not None
            else None
        ),
        "median_resolution_minutes": statistics.median(resolution_times) if resolution_times else None,
        "cost_assumptions": {
            "llm_cost_per_customer_turn_inr": settings.llm_cost_per_request_inr,
            "channel_cost_per_outbound_message_inr": settings.channel_cost_per_message_inr,
        },
        "note": "Rescued means a verified re-attempt, address fix, or prepaid switch. Cost assumes one LLM request per inbound turn and the configured channel price per outbound message. RTO and re-attempt success need final delivery scans.",
    }


@router.put("/integrations/tms")
def configure_mock_tms(
    request: TmsCredentialRequest, session: AdminDb, principal: AdminUser
) -> dict:
    settings = get_settings()
    if settings.tms_mode != "mock":
        raise HTTPException(
            status_code=503,
            detail="Live TMS credential setup is disabled until the API contract is verified",
        )
    try:
        adapter = get_tms_adapter()
    except (RuntimeError, OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Local mock TMS is not configured") from exc
    try:
        key_tenant = adapter.tenant_for_api_key(request.api_key.get_secret_value())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid local sandbox key") from exc
    if key_tenant != principal.tenant_id:
        raise HTTPException(status_code=403, detail="Sandbox key does not belong to this tenant")
    with session.begin():
        store_mock_credential(session, principal.tenant_id, request.api_key.get_secret_value())
    return {"configured": True, "mode": "mock", "tenant_id": principal.tenant_id}
