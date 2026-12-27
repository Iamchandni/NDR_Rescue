import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ndr_rescue.models import OperationState, TmsOperation


def operation_keys(
    tenant_id: str, awb: str, ndr_id: str, action: str, payload: dict
) -> tuple[str, str, str]:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    logical_key = f"{ndr_id}:{action}"
    idempotency_key = hashlib.sha256(
        "\x1f".join((tenant_id, awb, ndr_id, action, canonical)).encode("utf-8")
    ).hexdigest()
    return logical_key, idempotency_key, fingerprint

ALLOWED_TRANSITIONS = {
    OperationState.PENDING: {OperationState.CLAIMED, OperationState.CANCELED},
    OperationState.CLAIMED: {
        OperationState.SENT,
        OperationState.UNCERTAIN,
        OperationState.FAILED_FINAL,
        OperationState.NEEDS_HUMAN,
    },
    OperationState.SENT: {
        OperationState.VERIFIED,
        OperationState.UNCERTAIN,
        OperationState.FAILED_FINAL,
        OperationState.NEEDS_HUMAN,
    },
    OperationState.UNCERTAIN: {OperationState.RECONCILING, OperationState.NEEDS_HUMAN},
    OperationState.RECONCILING: {
        OperationState.VERIFIED,
        OperationState.UNCERTAIN,
        OperationState.NEEDS_HUMAN,
    },
    OperationState.VERIFIED: set(),
    OperationState.FAILED_FINAL: set(),
    OperationState.NEEDS_HUMAN: set(),
    OperationState.CANCELED: set(),
}


class InvalidOperationTransition(ValueError):
    pass


def transition_operation(
    session: Session,
    operation_id: UUID,
    target: OperationState,
    *,
    tms_reference: str | None = None,
    response_metadata: dict | None = None,
    error_code: str | None = None,
) -> TmsOperation:
    operation = session.scalar(
        select(TmsOperation).where(TmsOperation.id == operation_id).with_for_update()
    )
    if operation is None:
        raise LookupError("TMS operation not found")
    if target not in ALLOWED_TRANSITIONS[operation.state]:
        raise InvalidOperationTransition(f"Cannot transition {operation.state.value} to {target.value}")
    operation.state = target
    if target in {OperationState.SENT, OperationState.UNCERTAIN, OperationState.VERIFIED}:
        operation.lease_owner = None
        operation.lease_until = None
    if tms_reference is not None:
        operation.tms_reference = tms_reference
    if response_metadata is not None:
        operation.response_metadata = response_metadata
    operation.error_code = error_code
    return operation


def claim_next_operation(
    session: Session,
    owner: str,
    *,
    now: datetime | None = None,
    lease_seconds: int = 30,
) -> TmsOperation | None:
    claimed_at = now or datetime.now(timezone.utc)
    operation = session.scalar(
        select(TmsOperation)
        .where(TmsOperation.state == OperationState.PENDING)
        .order_by(TmsOperation.created_at, TmsOperation.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if operation is None:
        return None
    operation.state = OperationState.CLAIMED
    operation.lease_owner = owner
    operation.lease_until = claimed_at + timedelta(seconds=lease_seconds)
    operation.attempt_count += 1
    return operation


def mark_expired_claims_uncertain(session: Session, *, now: datetime | None = None) -> int:
    """Expired claims may have reached TMS; move them to reconciliation, never back to pending."""
    current = now or datetime.now(timezone.utc)
    result = session.execute(
        update(TmsOperation)
        .where(
            TmsOperation.state == OperationState.CLAIMED,
            TmsOperation.lease_until < current,
        )
        .values(
            state=OperationState.UNCERTAIN,
            lease_owner=None,
            lease_until=None,
            error_code="worker_lease_expired",
        )
    )
    return int(result.rowcount or 0)
import hashlib
import json
