import hashlib
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ndr_rescue.ai.local_provider import RuleBasedLocalProvider
from ndr_rescue.ai.openai_compatible import FallbackLanguageUnderstanding, OpenAICompatibleProvider
from ndr_rescue.ai.workflow import turn_workflow
from ndr_rescue.config import get_settings
from ndr_rescue.domain.conversation import (
    ConversationContext,
    ConversationPhase,
    DeliverySlot,
    Intent,
    NdrReason,
    ResolutionAction,
    detect_customer_controls,
)
from ndr_rescue.messaging.templates import response_text
from ndr_rescue.models import (
    Conversation,
    ConversationMessage,
    ConversationState,
    ConversationStatus,
    CustomerOptOut,
    NdrEvent,
    OperationState,
    OwnerMode,
    ScheduledJob,
    ShipmentOutcome,
    TmsOperation,
)
from ndr_rescue.security import MessageCipher
from ndr_rescue.tms.ledger import operation_keys
from ndr_rescue.services.outbox import cancel_pending_outbound, cancel_queued_reminder
from ndr_rescue.services.scheduler import cancel_pending_jobs
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.ports import TmsPort
from ndr_rescue.tms.transport import TmsHttpError, TmsTransportError, TmsUncertainWriteError


def _cipher() -> MessageCipher:
    return MessageCipher(get_settings().message_encryption_key.get_secret_value())


def store_message(
    session: Session,
    *,
    conversation: Conversation,
    sender: str,
    direction: str,
    text: str,
    status: str,
    idempotency_key: str | None = None,
) -> ConversationMessage:
    message_id = uuid4()
    encrypted = _cipher().encrypt(
        text,
        associated_data=f"{conversation.tenant_id}:{conversation.id}:{message_id}".encode(),
    )
    message = ConversationMessage(
        id=message_id,
        conversation_id=conversation.id,
        direction=direction,
        sender=sender,
        body_ciphertext=encrypted,
        idempotency_key=idempotency_key,
        status=status,
        sent_at=datetime.now(timezone.utc) if status == "sent" else None,
    )
    session.add(message)
    session.flush()
    return message


def initial_message(language: str | None, reason_code: str | None = None) -> str:
    opening_code = {
        "ADDRESS_ISSUE": "ask_address_line",
        "COD_NOT_READY": "offer_authorized_prepaid_flow",
        "CUSTOMER_REFUSED": "ask_re_attempt_preference",
        "FUTURE_DELIVERY_REQUESTED": "ask_date_or_slot",
    }.get(reason_code, "initial")
    return response_text(language, opening_code)


async def handle_customer_message(
    session: Session,
    *,
    conversation: Conversation,
    text: str,
    adapter: TmsPort,
    api_key: str,
    today_in_tms_timezone,
    now_in_tms_timezone=None,
) -> str | None:
    if conversation.status == ConversationStatus.OPTED_OUT or conversation.owner_mode == OwnerMode.CLOSED:
        return None
    state = session.scalar(
        select(ConversationState)
        .where(ConversationState.conversation_id == conversation.id)
        .with_for_update()
    )
    if state is None:
        raise LookupError("Conversation state not found")
    fields = _load_fields(state, conversation)
    incoming_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    previous_at = fields.get("last_inbound_at")
    is_recent_duplicate = False
    if fields.get("last_inbound_hash") == incoming_hash and previous_at:
        try:
            previous_time = datetime.fromisoformat(previous_at)
            is_recent_duplicate = (datetime.now(timezone.utc) - previous_time).total_seconds() < 30
        except (TypeError, ValueError):
            is_recent_duplicate = False
    if is_recent_duplicate:
        latest = session.scalar(
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation.id,
                ConversationMessage.direction == "outbound",
            )
            .order_by(ConversationMessage.created_at.desc())
            .limit(1)
        )
        if latest and latest.body_ciphertext:
            return _cipher().decrypt(
                latest.body_ciphertext,
                associated_data=f"{conversation.tenant_id}:{conversation.id}:{latest.id}".encode(),
            )
        return None

    inbound = store_message(
        session,
        conversation=conversation,
        sender="customer",
        direction="inbound",
        text=text,
        status="received",
    )
    cancel_pending_jobs(session, conversation.id)
    cancel_queued_reminder(session, conversation.id)
    append_timeline_event(
        session,
        tenant_id=conversation.tenant_id,
        awb=conversation.awb,
        event_type="customer_message_received",
        actor="customer",
        payload={"message_id": str(inbound.id)},
    )

    controls = detect_customer_controls(text)
    if controls.stop:
        await _apply_opt_out(
            session,
            conversation=conversation,
            adapter=adapter,
            api_key=api_key,
        )
        fields["last_inbound_hash"] = incoming_hash
        fields["last_inbound_at"] = datetime.now(timezone.utc).isoformat()
        _save_fields(session, state, conversation, fields)
        return None

    if conversation.owner_mode != OwnerMode.AI or conversation.status in {
        ConversationStatus.RESOLVED,
        ConversationStatus.OPTED_OUT,
        ConversationStatus.CLOSED_REFUSED,
        ConversationStatus.CLOSED_NO_RESPONSE,
    }:
        return None

    current_phase = ConversationPhase(state.state)
    context = ConversationContext(
        reason=NdrReason(state.reason_code),
        phase=current_phase,
        collected=fields.get("collected", {}),
        pending_action=(
            ResolutionAction(fields["pending_action"]) if fields.get("pending_action") else None
        ),
        pending_outcome=fields.get("pending_outcome"),
        reminder_count=int(fields.get("reminder_count", 0)),
        redirect_count=int(fields.get("redirect_count", 0)),
    )
    settings = get_settings()
    local_provider = RuleBasedLocalProvider()
    provider = local_provider
    if settings.llm_base_url and settings.llm_model and settings.llm_api_key.get_secret_value():
        provider = FallbackLanguageUnderstanding(
            OpenAICompatibleProvider(
                settings.llm_base_url,
                settings.llm_api_key.get_secret_value(),
                settings.llm_model,
                settings.llm_timeout_seconds,
            ),
            local_provider,
        )
    graph_result = await turn_workflow.ainvoke(
        {
            "message": text,
            "reason_code": state.reason_code,
            "conversation_phase": state.state,
            "prior_language": conversation.language,
            "address_field": fields.get("expected_address_field"),
            "today": today_in_tms_timezone,
            "now_local": now_in_tms_timezone,
            "context": context,
            "controls": controls,
            "provider": provider,
            "adapter": adapter,
            "api_key": api_key,
        }
    )
    turn = graph_result["turn"]
    if turn.language:
        conversation.language = turn.language
    serviceability = graph_result.get("pincode_serviceable")
    decision = graph_result["decision"]
    fields["expected_address_field"] = {
        "ask_address_line": "address_line",
        "ask_landmark": "landmark",
        "ask_pincode": "pincode",
        "ask_serviceable_valid_pincode": "pincode",
    }.get(decision.response_code)
    if decision.response_code == "ask_serviceable_valid_pincode" and turn.pincode:
        fields["last_rejected_pincode"] = turn.pincode
    fields.update(
        {
            "collected": context.collected,
            "pending_action": context.pending_action.value if context.pending_action else None,
            "pending_outcome": context.pending_outcome,
            "reminder_count": context.reminder_count,
            "redirect_count": context.redirect_count,
            "last_inbound_hash": incoming_hash,
            "last_inbound_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    _save_fields(session, state, conversation, fields)

    reply_code = decision.response_code
    if decision.action_to_execute:
        verified = await _execute_tms_action(
            session,
            conversation=conversation,
            action=decision.action_to_execute,
            details=decision.action_details,
            adapter=adapter,
            api_key=api_key,
        )
        if verified:
            context.phase = ConversationPhase.RESOLVED
            state.state = context.phase.value
            conversation.status = ConversationStatus.RESOLVED
            conversation.resolved_at = datetime.now(timezone.utc)
            context.pending_action = None
            context.pending_outcome = None
            fields["pending_action"] = None
            fields["pending_outcome"] = None
            _save_fields(session, state, conversation, fields)
            reply_code = "confirmed_action_ready"
        else:
            context.phase = ConversationPhase.ESCALATED
            state.state = context.phase.value
            conversation.status = ConversationStatus.ESCALATED
            conversation.owner_mode = OwnerMode.PAUSED
            reply_code = "human_requested"
    else:
        conversation.status = _status_for_phase(decision.phase)
        state.state = decision.phase.value
        if decision.escalate:
            conversation.owner_mode = OwnerMode.PAUSED

    if reply_code == "confirm_proposed_outcome":
        reply = _confirmation_message(conversation.language, decision, fields)
    elif (
        reply_code == "confirmed_action_ready"
        and decision.action_to_execute == ResolutionAction.PREPAID
        and decision.action_details.get("payment_link")
    ):
        reply = response_text(conversation.language, "prepaid_link_sent").format(
            link=decision.action_details["payment_link"]
        )
    else:
        reply = response_text(conversation.language, reply_code)
    fields["last_response_code"] = reply_code
    _save_fields(session, state, conversation, fields)
    store_message(
        session,
        conversation=conversation,
        sender="ai",
        direction="outbound",
        text=reply,
        status="sent",
    )
    append_timeline_event(
        session,
        tenant_id=conversation.tenant_id,
        awb=conversation.awb,
        event_type="agent_message_recorded",
        actor="ai",
        payload={"response_code": reply_code},
    )
    return reply


def _confirmation_message(language: str | None, decision, fields: dict) -> str:
    action = decision.action_to_execute or fields.get("pending_action")
    details = decision.action_details or fields.get("pending_outcome") or {}
    if action == ResolutionAction.REATTEMPT or action == ResolutionAction.REATTEMPT.value:
        return response_text(language, "confirm_reattempt").format(
            date=details.get("scheduled_date", ""), slot=details.get("slot", "")
        )
    if action == ResolutionAction.ADDRESS_UPDATE or action == ResolutionAction.ADDRESS_UPDATE.value:
        return response_text(language, "confirm_address").format(
            address_line=details.get("address_line", ""),
            landmark=details.get("landmark", ""),
            pincode=details.get("pincode", ""),
        )
    return response_text(language, "confirm_prepaid" if action in {ResolutionAction.PREPAID, ResolutionAction.PREPAID.value} else "confirm_rto")


async def _execute_tms_action(
    session: Session,
    *,
    conversation: Conversation,
    action: ResolutionAction,
    details: dict,
    adapter: TmsPort,
    api_key: str,
) -> bool:
    ndr = session.get(NdrEvent, conversation.ndr_event_id)
    if ndr is None:
        return False
    logical_key, idempotency_key, fingerprint = operation_keys(
        conversation.tenant_id, conversation.awb, ndr.source_event_id, action.value, details
    )
    existing = session.scalar(
        select(TmsOperation).where(
            TmsOperation.tenant_id == conversation.tenant_id,
            TmsOperation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        operation = existing
        if existing.state == OperationState.VERIFIED:
            result = {"verified": True}
        elif existing.state in {OperationState.UNCERTAIN, OperationState.RECONCILING}:
            existing.state = OperationState.RECONCILING
            try:
                result = await adapter.reconcile(
                    api_key,
                    idempotency_key,
                    awb=conversation.awb,
                    action=action.value,
                    details=details,
                )
            except (TmsHttpError, TmsTransportError, TmsUncertainWriteError):
                result = None
            if not result or result.get("verified") is not True:
                existing.state = OperationState.NEEDS_HUMAN
                existing.error_code = "tms_reconciliation_inconclusive"
                return False
        else:
            return False
    else:
        # A changed payload remains the same logical operation for this NDR.
        prior_logical_operation = session.scalar(
            select(TmsOperation).where(
                TmsOperation.tenant_id == conversation.tenant_id,
                TmsOperation.logical_operation_key == logical_key,
            )
        )
        if prior_logical_operation is not None:
            return False

        operation = TmsOperation(
            tenant_id=conversation.tenant_id,
            conversation_id=conversation.id,
            awb=conversation.awb,
            operation_type=action.value,
            logical_operation_key=logical_key,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            state=OperationState.CLAIMED,
            attempt_count=1,
        )
        session.add(operation)
        session.flush()

        try:
            if action == ResolutionAction.REATTEMPT:
                from datetime import date

                attempt_date = date.fromisoformat(str(details["scheduled_date"]))
                result = await adapter.create_reattempt(
                    api_key,
                    conversation.awb,
                    attempt_date,
                    DeliverySlot(str(details["slot"])),
                    idempotency_key,
                )
            elif action == ResolutionAction.ADDRESS_UPDATE:
                result = await adapter.update_address(
                    api_key,
                    conversation.awb,
                    {
                        "line1": str(details.get("line1", details.get("address_line", ""))),
                        "landmark": str(details.get("landmark", "")),
                        "city": str(details.get("city", conversation.city)),
                        "pincode": str(details.get("pincode", "")),
                    },
                    idempotency_key,
                )
            elif action == ResolutionAction.PREPAID:
                result = await adapter.start_prepaid(api_key, conversation.awb, idempotency_key)
            else:
                result = await adapter.confirm_rto(api_key, conversation.awb, idempotency_key)
        except (KeyError, ValueError, TmsHttpError, TmsTransportError, TmsUncertainWriteError):
            operation.state = OperationState.NEEDS_HUMAN
            operation.error_code = "tms_action_failed"
            return False
    if result.get("verified") is not True:
        operation.state = OperationState.NEEDS_HUMAN
        operation.error_code = "tms_verification_failed"
        return False
    if action == ResolutionAction.PREPAID and result.get("payment_link"):
        details["payment_link"] = str(result["payment_link"])
    operation.state = OperationState.VERIFIED
    operation.tms_reference = result.get("reference")
    operation.response_metadata = {"verified": True, "adapter": type(adapter).__name__}
    outcome = session.scalar(
        select(ShipmentOutcome).where(ShipmentOutcome.conversation_id == conversation.id)
    )
    details_ciphertext = _cipher().encrypt(
        json.dumps(details, ensure_ascii=False, sort_keys=True),
        associated_data=f"{conversation.tenant_id}:{conversation.id}:outcome".encode(),
    )
    if outcome is None:
        outcome = ShipmentOutcome(
            conversation_id=conversation.id,
            operation_id=operation.id,
            outcome=action.value,
            details_ciphertext=details_ciphertext,
            confirmed_at=datetime.now(timezone.utc),
            verified_at=datetime.now(timezone.utc),
        )
        session.add(outcome)
    else:
        outcome.operation_id = operation.id
        outcome.outcome = action.value
        outcome.details_ciphertext = details_ciphertext
        outcome.confirmed_at = datetime.now(timezone.utc)
        outcome.verified_at = datetime.now(timezone.utc)
    append_timeline_event(
        session,
        tenant_id=conversation.tenant_id,
        awb=conversation.awb,
        event_type="tms_action_verified",
        actor="tms",
        payload={"operation": action.value, "reference": result.get("reference")},
    )
    return True


async def _apply_opt_out(
    session: Session,
    *,
    conversation: Conversation,
    adapter: TmsPort,
    api_key: str,
) -> None:
    conversation.status = ConversationStatus.OPTED_OUT
    conversation.owner_mode = OwnerMode.CLOSED
    cancel_pending_jobs(session, conversation.id)
    cancel_pending_outbound(session, conversation.id)
    identity_hash = conversation.customer_identity_hash
    if identity_hash:
        existing = session.scalar(
            select(CustomerOptOut).where(
                CustomerOptOut.tenant_id == conversation.tenant_id,
                CustomerOptOut.identity_hash == identity_hash,
                CustomerOptOut.scope == "all_automated",
            )
        )
        if existing is None:
            session.add(
                CustomerOptOut(
                    tenant_id=conversation.tenant_id,
                    identity_hash=identity_hash,
                    scope="all_automated",
                    conversation_id=conversation.id,
                )
            )
        event = session.get(NdrEvent, conversation.ndr_event_id)
        if event is None:
            return
        logical_key, idempotency_key, fingerprint = operation_keys(
            conversation.tenant_id,
            conversation.awb,
            event.source_event_id,
            "opt_out",
            {},
        )
        operation = session.scalar(
            select(TmsOperation).where(
                TmsOperation.tenant_id == conversation.tenant_id,
                TmsOperation.idempotency_key == idempotency_key,
            )
        )
        if operation is None:
            operation = TmsOperation(
                tenant_id=conversation.tenant_id,
                conversation_id=conversation.id,
                awb=conversation.awb,
                operation_type="opt_out",
                logical_operation_key=logical_key,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
                state=OperationState.CLAIMED,
                attempt_count=1,
            )
            session.add(operation)
            session.flush()
            try:
                result = await adapter.opt_out(api_key, conversation.awb, idempotency_key)
            except (ValueError, TmsHttpError, TmsTransportError, TmsUncertainWriteError):
                result = {"verified": False}
            if result.get("verified") is True:
                operation.state = OperationState.VERIFIED
                operation.tms_reference = result.get("reference")
                operation.response_metadata = {"verified": True, "adapter": type(adapter).__name__}
            else:
                operation.state = OperationState.NEEDS_HUMAN
                operation.error_code = "opt_out_verification_failed"
        elif operation.state in {OperationState.UNCERTAIN, OperationState.RECONCILING}:
            operation.state = OperationState.RECONCILING
            try:
                result = await adapter.reconcile(
                    api_key,
                    idempotency_key,
                    awb=conversation.awb,
                    action="opt_out",
                    details={},
                )
            except (TmsHttpError, TmsTransportError, TmsUncertainWriteError):
                result = None
            if result and result.get("verified") is True:
                operation.state = OperationState.VERIFIED
                operation.response_metadata = {"verified": True, "adapter": type(adapter).__name__}
            else:
                operation.state = OperationState.NEEDS_HUMAN
                operation.error_code = "opt_out_verification_failed"
        if operation.state == OperationState.VERIFIED:
            outcome = session.scalar(
                select(ShipmentOutcome).where(ShipmentOutcome.conversation_id == conversation.id)
            )
            encrypted_details = _cipher().encrypt(
                "{}", associated_data=f"{conversation.tenant_id}:{conversation.id}:outcome".encode()
            )
            if outcome is None:
                session.add(
                    ShipmentOutcome(
                        conversation_id=conversation.id,
                        operation_id=operation.id,
                        outcome="opt_out",
                        details_ciphertext=encrypted_details,
                        confirmed_at=datetime.now(timezone.utc),
                        verified_at=datetime.now(timezone.utc),
                    )
                )
            else:
                outcome.operation_id = operation.id
                outcome.outcome = "opt_out"
                outcome.details_ciphertext = encrypted_details
                outcome.verified_at = datetime.now(timezone.utc)
    state = session.get(ConversationState, conversation.id)
    if state:
        state.state = ConversationPhase.OPTED_OUT.value
    append_timeline_event(
        session,
        tenant_id=conversation.tenant_id,
        awb=conversation.awb,
        event_type="customer_opted_out",
        actor="customer",
        payload={},
    )


def _load_fields(state: ConversationState, conversation: Conversation) -> dict:
    if not state.collected_fields_ciphertext:
        return {}
    raw = _cipher().decrypt(
        state.collected_fields_ciphertext,
        associated_data=f"{conversation.tenant_id}:{conversation.id}:state".encode(),
    )
    return json.loads(raw)


def _save_fields(
    session: Session, state: ConversationState, conversation: Conversation, fields: dict
) -> None:
    state.collected_fields_ciphertext = _cipher().encrypt(
        json.dumps(fields, ensure_ascii=False, sort_keys=True),
        associated_data=f"{conversation.tenant_id}:{conversation.id}:state".encode(),
    )


def _status_for_phase(phase: ConversationPhase) -> ConversationStatus:
    return ConversationStatus(phase.value)
