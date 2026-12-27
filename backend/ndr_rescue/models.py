import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    Uuid,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ndr_rescue.db import Base


class ConversationStatus(str, enum.Enum):
    NEW = "new"
    OUTREACH_PENDING = "outreach_pending"
    ACTIVE = "active"
    RESOLVING = "resolving"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    ACTION_PENDING = "action_pending"
    VERIFYING = "verifying"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    CLOSED_REFUSED = "closed_refused"
    OPTED_OUT = "opted_out"
    CLOSED_NO_RESPONSE = "closed_no_response"


class OwnerMode(str, enum.Enum):
    AI = "ai"
    HUMAN = "human"
    PAUSED = "paused"
    CLOSED = "closed"


class OperationState(str, enum.Enum):
    PENDING = "pending"
    CLAIMED = "claimed"
    SENT = "sent"
    UNCERTAIN = "uncertain"
    RECONCILING = "reconciling"
    VERIFIED = "verified"
    FAILED_FINAL = "failed_final"
    NEEDS_HUMAN = "needs_human"
    CANCELED = "canceled"


class BaseRow:
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class BrandConfig(Base, BaseRow):
    __tablename__ = "brand_configs"
    __table_args__ = (UniqueConstraint("tenant_id", "brand", name="uq_brand_tenant_brand"),)

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    brand: Mapped[str] = mapped_column(String(160), nullable=False)
    enabled_actions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    supported_languages: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    tone_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TmsCredential(Base, BaseRow):
    __tablename__ = "tms_credentials"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_tms_credential_tenant"),)

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    mode: Mapped[str] = mapped_column(String(24), nullable=False)
    api_key_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TmsPollCursor(Base, BaseRow):
    __tablename__ = "tms_poll_cursors"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_tms_poll_cursor_tenant"),)

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    next_page: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class NdrEvent(Base, BaseRow):
    __tablename__ = "ndr_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "source_event_id", name="uq_ndr_tenant_source_event"),
        Index("ix_ndr_tenant_occurred", "tenant_id", "occurred_at"),
        Index("ix_ndr_tenant_brand_reason", "tenant_id", "brand", "reason_code"),
    )

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    customer_identity_hash: Mapped[str | None] = mapped_column(String(128))
    awb: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    brand: Mapped[str] = mapped_column(String(160), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Conversation(Base, BaseRow):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("ndr_event_id", name="uq_conversation_ndr_event"),
        Index("ix_conversations_tenant_status_updated", "tenant_id", "status", "updated_at"),
        Index("ix_conversations_tenant_brand_city", "tenant_id", "brand", "city"),
    )

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    ndr_event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ndr_events.id", ondelete="RESTRICT"), nullable=False
    )
    awb: Mapped[str] = mapped_column(String(160), nullable=False)
    brand: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    customer_identity_hash: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[ConversationStatus] = mapped_column(
        Enum(ConversationStatus, name="conversation_status"), nullable=False, default=ConversationStatus.NEW
    )
    owner_mode: Mapped[OwnerMode] = mapped_column(
        Enum(OwnerMode, name="owner_mode"), nullable=False, default=OwnerMode.AI
    )
    language: Mapped[str | None] = mapped_column(String(32))
    assigned_agent_id: Mapped[str | None] = mapped_column(String(160))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ConversationMessage(Base, BaseRow):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "idempotency_key", name="uq_message_idempotency"),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    sender: Mapped[str] = mapped_column(String(32), nullable=False)
    body_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    channel_message_id: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="stored")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(160))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConversationState(Base):
    __tablename__ = "conversation_states"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT"), primary_key=True
    )
    state: Mapped[str] = mapped_column(String(48), nullable=False, default="new")
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    collected_fields_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TmsOperation(Base, BaseRow):
    __tablename__ = "tms_operations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_tms_tenant_idempotency"),
        UniqueConstraint("tenant_id", "logical_operation_key", name="uq_tms_tenant_logical_operation"),
        Index("ix_tms_state_created", "state", "created_at"),
    )

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT")
    )
    awb: Mapped[str] = mapped_column(String(160), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(48), nullable=False)
    logical_operation_key: Mapped[str] = mapped_column(String(200), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[OperationState] = mapped_column(
        Enum(OperationState, name="operation_state"), nullable=False, default=OperationState.PENDING
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(160))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tms_reference: Mapped[str | None] = mapped_column(String(200))
    response_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(100))


class ShipmentOutcome(Base, BaseRow):
    __tablename__ = "shipment_outcomes"
    __table_args__ = (UniqueConstraint("conversation_id", name="uq_outcome_conversation"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False
    )
    operation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tms_operations.id", ondelete="RESTRICT")
    )
    outcome: Mapped[str] = mapped_column(String(48), nullable=False)
    details_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShipmentTimelineEvent(Base, BaseRow):
    __tablename__ = "shipment_timeline_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "awb", "sequence", name="uq_timeline_sequence"),
        Index("ix_timeline_tenant_awb_sequence", "tenant_id", "awb", "sequence"),
    )

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    awb: Mapped[str] = mapped_column(String(160), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class CustomerOptOut(Base, BaseRow):
    __tablename__ = "customer_opt_outs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "identity_hash", "scope", name="uq_optout_identity_scope"),
    )

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    identity_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False, default="all_automated")
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT")
    )


class HumanAgentAssignment(Base, BaseRow):
    __tablename__ = "human_agent_assignments"
    __table_args__ = (
        Index(
            "uq_assignment_active_conversation",
            "conversation_id",
            unique=True,
            postgresql_where=text("released_at IS NULL"),
            sqlite_where=text("released_at IS NULL"),
        ),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False
    )
    agent_id: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScheduledJob(Base, BaseRow):
    __tablename__ = "scheduled_jobs"
    __table_args__ = (
        UniqueConstraint("conversation_id", "kind", name="uq_scheduled_job_kind"),
        Index("ix_scheduled_jobs_due", "state", "due_at"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationRun(Base, BaseRow):
    __tablename__ = "evaluation_runs"

    dataset_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    aggregate_metrics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    report_path: Mapped[str | None] = mapped_column(Text)


class EvaluationCaseResult(Base, BaseRow):
    __tablename__ = "evaluation_case_results"
    __table_args__ = (
        UniqueConstraint("run_id", "case_id", name="uq_eval_run_case"),
        Index("ix_eval_case_run", "run_id", "case_id"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    case_id: Mapped[str] = mapped_column(String(160), nullable=False)
    gold_outcome_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    predicted_outcome_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    metric_results: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


