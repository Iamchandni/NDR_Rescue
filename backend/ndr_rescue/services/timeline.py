from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ndr_rescue.models import ShipmentTimelineEvent


def append_timeline_event(
    session: Session,
    *,
    tenant_id: str,
    awb: str,
    event_type: str,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> ShipmentTimelineEvent:
    if session.get_bind().dialect.name == "postgresql":
        session.execute(
            select(func.pg_advisory_xact_lock(func.hashtext(f"{tenant_id}\0{awb}")))
        )
    last_sequence = session.scalar(
        select(func.max(ShipmentTimelineEvent.sequence)).where(
            ShipmentTimelineEvent.tenant_id == tenant_id,
            ShipmentTimelineEvent.awb == awb,
        )
    )
    event = ShipmentTimelineEvent(
        tenant_id=tenant_id,
        awb=awb,
        sequence=(last_sequence or 0) + 1,
        event_type=event_type,
        actor=actor,
        payload=payload or {},
    )
    session.add(event)
    session.flush()
    return event
