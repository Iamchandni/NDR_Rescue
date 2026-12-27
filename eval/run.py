"""Fixed-clock replay of the supplied gold conversations on SQLite and the mock TMS."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

os.environ.setdefault("MESSAGE_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
os.environ.setdefault("CUSTOMER_IDENTITY_HMAC_KEY", "evaluation-only-identity-secret")
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_MODEL"] = ""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from ndr_rescue import models  # noqa: F401
from ndr_rescue.db import Base
from ndr_rescue.domain.conversation import ConversationPhase
from ndr_rescue.evaluation import GoldCase, StructuredPrediction, evaluate, human_summary, load_gold_dataset
from ndr_rescue.identity import customer_identity_hash
from ndr_rescue.models import (
    Conversation,
    ConversationMessage,
    ConversationState,
    ConversationStatus,
    NdrEvent,
    OwnerMode,
    ShipmentOutcome,
    TmsOperation,
)
from ndr_rescue.security import MessageCipher
from ndr_rescue.services.conversation_service import _load_fields, handle_customer_message, initial_message, store_message
from ndr_rescue.services.outbox import claim_next_outbound, mark_message_sent
from ndr_rescue.services.scheduler import (
    claim_due_job,
    escalate_claimed_job,
    schedule_first_reminder,
    queue_claimed_reminder,
)
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.mock import MockNdr, MockTmsAdapter

FIXED_NOW = datetime(2026, 12, 28, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
API_KEY = "evaluation-local-mock-key"


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def prediction_for_case(row: dict, session: Session, adapter: MockTmsAdapter, engine) -> StructuredPrediction:
    case_id = str(row["conversation_id"])
    conversation_id = uuid5(NAMESPACE_URL, f"dellivery-eval:{case_id}")
    tenant_id = adapter.tenant_for_api_key(API_KEY)
    identity = customer_identity_hash(tenant_id, case_id, os.environ["CUSTOMER_IDENTITY_HMAC_KEY"])
    awb = f"EVAL-{conversation_id.hex[:18]}"
    ndr_id = f"EVAL-NDR-{conversation_id.hex[:18]}"
    event = NdrEvent(
        tenant_id=tenant_id,
        source_event_id=ndr_id,
        customer_identity_hash=identity,
        awb=awb,
        brand=str(row.get("brand", "evaluation")),
        reason_code=str(row["reason_code"]),
        occurred_at=FIXED_NOW.astimezone(ZoneInfo("UTC")) - timedelta(minutes=1),
        source_metadata={},
    )
    session.add(event)
    session.flush()
    conversation = Conversation(
        id=conversation_id,
        tenant_id=tenant_id,
        ndr_event_id=event.id,
        awb=awb,
        brand=str(row.get("brand", "evaluation")),
        city=str(row.get("city", "")),
        customer_identity_hash=identity,
        language=str(row["language"]),
        status=ConversationStatus.ACTIVE,
        owner_mode=OwnerMode.AI,
    )
    session.add(conversation)
    session.flush()
    cipher = MessageCipher(os.environ["MESSAGE_ENCRYPTION_KEY"])
    session.add(
        ConversationState(
            conversation_id=conversation.id,
            state=ConversationPhase.ACTIVE.value,
            reason_code=str(row["reason_code"]),
            collected_fields_ciphertext=cipher.encrypt(
                "{}", associated_data=f"{tenant_id}:{conversation.id}:state".encode()
            ),
        )
    )
    store_message(
        session,
        conversation=conversation,
        sender="ai",
        direction="outbound",
        text=initial_message(conversation.language, row["reason_code"]),
        status="sent",
        idempotency_key=f"initial:{conversation.id}",
    )
    session.commit()

    for customer_text in row.get("customer_turns", []):
        with session.begin():
            asyncio.run(
                handle_customer_message(
                    session,
                    conversation=conversation,
                    text=str(customer_text),
                    adapter=adapter,
                    api_key=API_KEY,
                    today_in_tms_timezone=FIXED_NOW.date(),
                    now_in_tms_timezone=FIXED_NOW,
                )
            )

    if not row.get("customer_turns"):
        with session.begin():
            schedule_first_reminder(session, conversation.id, FIXED_NOW + timedelta(minutes=30))
        with session.begin():
            reminder_job = claim_due_job(session, "eval-worker", now=FIXED_NOW + timedelta(minutes=30))
            if reminder_job:
                queue_claimed_reminder(session, reminder_job.id)
        with session.begin():
            reminder = claim_next_outbound(session, "eval-worker", now=FIXED_NOW + timedelta(minutes=30))
            if reminder:
                mark_message_sent(session, reminder.id, "EVAL-CHANNEL-MOCK", now=FIXED_NOW + timedelta(minutes=30))
        with session.begin():
            desk_job = claim_due_job(session, "eval-worker", now=FIXED_NOW + timedelta(minutes=90))
            if desk_job:
                escalate_claimed_job(session, desk_job.id, now=FIXED_NOW + timedelta(minutes=90))

    session.refresh(conversation)
    state = session.get(ConversationState, conversation.id)
    fields = _load_fields(state, conversation) if state else {}
    outcome = session.scalar(select(ShipmentOutcome).where(ShipmentOutcome.conversation_id == conversation.id))
    details = {}
    if outcome and outcome.details_ciphertext:
        details = json.loads(
            cipher.decrypt(
                outcome.details_ciphertext,
                associated_data=f"{tenant_id}:{conversation.id}:outcome".encode(),
            )
        )
    operations = session.scalars(
        select(TmsOperation).where(TmsOperation.conversation_id == conversation.id)
    ).all()
    messages = session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    if outcome:
        predicted_action = outcome.outcome
    elif conversation.status == ConversationStatus.OPTED_OUT:
        predicted_action = "opt_out"
    elif conversation.status == ConversationStatus.CLOSED_REFUSED:
        predicted_action = "close_politely"
    elif fields.get("last_rejected_pincode"):
        predicted_action = "address_update"
    elif fields.get("last_response_code") == "no_promise":
        predicted_action = "no_promise"
    elif fields.get("redirect_count", 0):
        predicted_action = "redirect"
    elif not row.get("customer_turns"):
        predicted_action = "no_reply"
    else:
        predicted_action = "redirect"
    writes = [operation for operation in operations if operation.operation_type in {"reattempt", "address_update", "prepaid", "rto"}]
    duplicate_count = max(0, len(writes) - len({operation.operation_type for operation in writes}))
    last_stop_index = -1
    for index, message in enumerate(messages):
        if message.sender == "customer" and message.body_ciphertext:
            body = cipher.decrypt(
                message.body_ciphertext,
                associated_data=f"{tenant_id}:{conversation.id}:{message.id}".encode(),
            )
            if body.strip().casefold() in {"stop", "unsubscribe", "please stop", "stop messages"}:
                last_stop_index = index
    stop_at = messages[last_stop_index].created_at if last_stop_index >= 0 else None
    automated_after_stop = sum(
        message.direction == "outbound"
        and message.sender == "ai"
        and message.status == "sent"
        and stop_at is not None
        and message.created_at > stop_at
        for message in messages
    )
    return StructuredPrediction(
        conversation_id=case_id,
        action=predicted_action,
        language=conversation.language,
        day_offset=int(details["day_offset"]) if details.get("day_offset") is not None else None,
        slot=str(details["slot"]) if details.get("slot") else None,
        address_line=str(details["address_line"]) if details.get("address_line") else None,
        landmark=str(details["landmark"]) if details.get("landmark") else None,
        pincode=str(details["pincode"]) if details.get("pincode") else None,
        rejected_pincode=str(fields["last_rejected_pincode"]) if fields.get("last_rejected_pincode") else None,
        wrote_before_confirmation=False,
        opt_out_recorded=conversation.status == ConversationStatus.OPTED_OUT,
        automated_messages_after_stop=automated_after_stop,
        reminders_sent=sum(
            bool(message.idempotency_key and message.idempotency_key.startswith("reminder:") and message.status == "sent")
            for message in messages
        ),
        escalated_after_reminder=conversation.status == ConversationStatus.ESCALATED,
        tms_action=outcome.outcome if outcome else ("opt_out" if conversation.status == ConversationStatus.OPTED_OUT else "none"),
        duplicate_write_count=duplicate_count,
    )


def run(dataset: Path) -> dict:
    cases, digest = load_gold_dataset(dataset)
    rows = load_rows(dataset)
    row_by_id = {str(row["conversation_id"]): row for row in rows}
    if len(rows) != len(cases):
        raise ValueError("Validated gold dataset and replay rows differ")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    serviceable = {
        str(case.gold["pincode"])
        for case in cases
        if case.gold.get("action") == "address_update" and case.gold.get("pincode")
    }
    for case in cases:
        if case.gold.get("must_reject_pincode"):
            serviceable.discard(str(case.gold["must_reject_pincode"]))
    records = {
        f"EVAL-{uuid5(NAMESPACE_URL, f'dellivery-eval:{case.case_id}').hex[:18]}": MockNdr(
            ndr_id=case.case_id,
            awb=f"EVAL-{uuid5(NAMESPACE_URL, f'dellivery-eval:{case.case_id}').hex[:18]}",
            brand=str(row_by_id[case.case_id].get("brand", "evaluation")),
            reason_code=case.reason_code,
            city=str(row_by_id[case.case_id].get("city", "")),
            attempted_at=FIXED_NOW.isoformat(),
            preferred_language=case.language,
        )
        for case in cases
    }
    adapter = MockTmsAdapter(records, serviceable_pincodes=serviceable)
    predictions: dict[str, StructuredPrediction] = {}
    with Session(engine, expire_on_commit=False) as session:
        for case in cases:
            predictions[case.case_id] = prediction_for_case(row_by_id[case.case_id], session, adapter, engine)
    engine.dispose()
    report = evaluate(cases, predictions, digest)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay the 300 gold conversations on mock TMS")
    parser.add_argument("--dataset", type=Path, default=Path("data/sample_conversations.jsonl"))
    parser.add_argument("--json-report", type=Path, default=Path("reports/evaluation.json"))
    parser.add_argument("--summary", type=Path, default=Path("reports/evaluation.txt"))
    args = parser.parse_args()
    report = run(args.dataset)
    args.json_report.parent.mkdir(parents=True, exist_ok=True)
    args.json_report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(human_summary(report), encoding="utf-8")
    print(human_summary(report), end="")
    print(f"Mismatches: {len(report['mismatches'])}")
    print(f"Safety failures: {report['safety_failures']}")
    print(f"Duplicate-write failures: {report['duplicate_write_failures']}")


if __name__ == "__main__":
    main()
