from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
import re
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NdrReason(StrEnum):
    ADDRESS_ISSUE = "ADDRESS_ISSUE"
    COD_NOT_READY = "COD_NOT_READY"
    CUSTOMER_NOT_REACHABLE = "CUSTOMER_NOT_REACHABLE"
    CUSTOMER_REFUSED = "CUSTOMER_REFUSED"
    FUTURE_DELIVERY_REQUESTED = "FUTURE_DELIVERY_REQUESTED"


class Intent(StrEnum):
    REATTEMPT = "reattempt"
    ADDRESS_CORRECTION = "address_correction"
    PREPAID = "prepaid"
    NEVER_ORDERED = "never_ordered"
    HOUSEHOLD_ORDERED = "household_ordered"
    HOUSEHOLD_NOT_ORDERED = "household_not_ordered"
    CONFIRM = "confirm"
    REJECT = "reject"
    HUMAN = "human"
    REFUSE = "refuse"
    UNKNOWN = "unknown"
    NO_PROMISE = "no_promise"


class ResolutionAction(StrEnum):
    REATTEMPT = "reattempt"
    ADDRESS_UPDATE = "address_update"
    PREPAID = "prepaid"
    RTO = "rto"


class DeliverySlot(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"


class ConversationPhase(StrEnum):
    ACTIVE = "active"
    RESOLVING = "resolving"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    ACTION_PENDING = "action_pending"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    CLOSED_REFUSED = "closed_refused"
    OPTED_OUT = "opted_out"
    CLOSED_NO_RESPONSE = "closed_no_response"


class ExtractedTurn(BaseModel):
    """Allowlisted, structured LLM output. Raw tool calls are not represented."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    language: str = Field(min_length=2, max_length=24)
    intent: Intent
    day_offset: int | None = Field(default=None, ge=0, le=3)
    slot: DeliverySlot | None = None
    address_line: str | None = Field(default=None, max_length=400)
    house_number: str | None = Field(default=None, max_length=80)
    landmark: str | None = Field(default=None, max_length=200)
    pincode: str | None = Field(default=None, max_length=16)
    household_ordered: bool | None = None
    abusive: bool = False

    @field_validator("pincode")
    @classmethod
    def normalize_pincode(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class LanguageUnderstandingProvider(Protocol):
    async def extract(self, masked_message: str, allowed_context: dict) -> ExtractedTurn: ...


class ResponseDraftProvider(Protocol):
    async def draft(self, language: str, response_code: str, safe_fields: dict) -> str: ...


@dataclass
class ConversationContext:
    reason: NdrReason
    phase: ConversationPhase = ConversationPhase.ACTIVE
    collected: dict[str, str | int | bool] = field(default_factory=dict)
    pending_action: ResolutionAction | None = None
    pending_outcome: dict[str, str | int] | None = None
    reminder_count: int = 0
    redirect_count: int = 0


@dataclass(frozen=True)
class Decision:
    phase: ConversationPhase
    response_code: str
    action_to_execute: ResolutionAction | None = None
    action_details: dict[str, str | int] = field(default_factory=dict)
    record_opt_out: bool = False
    cancel_reminders: bool = False
    escalate: bool = False


@dataclass(frozen=True)
class CustomerControls:
    stop: bool = False
    confirmed: bool = False
    rejected: bool = False


def detect_customer_controls(message: str) -> CustomerControls:
    """Recognize high-impact controls locally from whole-message phrases."""
    normalized = re.sub(r"[\s.!?,;:।]+", " ", message.casefold()).strip()
    stop_phrases = {
        "stop",
        "please stop",
        "unsubscribe",
        "stop messaging",
        "stop messages",
        "no more messages",
        "stop contacting me",
        "do not contact me",
        "dont contact me",
        "don't contact me",
        "dont message me",
        "don't message me",
        "dont send messages",
        "don't send messages",
        "please dont message",
        "please don't message",
        "band karo",
        "band kar do",
        "message band karo",
        "messages band karo",
        "message mat bhejo",
        "msg mat bhejo",
        "ab message mat bhejo",
        "message mat bhejna",
        "aage se message mat bhejo",
        "ab message mat karna",
        "\u092c\u0902\u0926 \u0915\u0930\u094b",
        "\u0938\u0902\u0926\u0947\u0936 \u092e\u0924 \u092d\u0947\u091c\u094b",
        "\u092e\u0948\u0938\u0947\u091c \u092e\u0924 \u092d\u0947\u091c\u094b",
        "\u0905\u092c \u092e\u0948\u0938\u0947\u091c \u092e\u0924 \u092d\u0947\u091c\u094b",
        "\u0ba8\u0bbf\u0bb1\u0bc1\u0ba4\u0bcd\u0ba4\u0bc1",
        "\u0b9a\u0bc6\u0baf\u0bcd\u0ba4\u0bbf \u0b85\u0ba9\u0bc1\u0baa\u0bcd\u0baa\u0bbe\u0ba4\u0bc7",
        "do not message me",
        "बंद करो",
        "बंद करें",
        "अब मैसेज मत भेजो",
        "செய்தி அனுப்பாதே",
        "நிறுத்து",
    }
    confirm_phrases = {
        "yes",
        "yeah",
        "correct",
        "yes correct",
        "yes that is correct",
        "yes please",
        "haan sahi hai",
        "हाँ सही है",
        "that's correct",
        "thats correct",
        "confirm",
        "please do",
        "haan",
        "han",
        "sahi hai",
        "theek hai",
        "ठीक है",
        "हाँ",
        "हां",
        "सही है",
        "कर दीजिए",
        "ஆம்",
        "ஆமாம்",
        "சரி",
        "சரிதான்",
        "ஆம் சரி",
        "ஆமாம் சரி",
    }
    reject_phrases = {
        "no",
        "nope",
        "wrong",
        "not correct",
        "nahin",
        "nahi",
        "galat hai",
        "नहीं",
        "गलत है",
        "இல்லை",
    }
    stop_command = normalized in stop_phrases
    if not stop_command and "bus stop" not in normalized:
        stop_command = bool(
            re.search(
                r"\bstop(?:\s+\w+){0,2}\s+(?:messages?|msg|texting|calling|contacting|sending)\b",
                normalized,
            )
            or ("stop" in normalized.split() and "band" in normalized.split() and "karo" in normalized.split())
        )
    return CustomerControls(
        stop=stop_command,
        confirmed=normalized in confirm_phrases,
        rejected=normalized in reject_phrases,
    )


SLOT_END_HOUR = {
    DeliverySlot.MORNING: 12,
    DeliverySlot.AFTERNOON: 17,
    DeliverySlot.EVENING: 22,
}


def validate_reattempt(
    day_offset: int,
    slot: DeliverySlot,
    today: date,
    now_local: datetime | None = None,
) -> date:
    if day_offset not in {0, 1, 2, 3}:
        raise ValueError("Re-attempt must be scheduled today through three days ahead")
    attempt_date = today + timedelta(days=day_offset)
    if attempt_date.weekday() == 6:
        raise ValueError("Sunday re-attempts are not allowed")
    if slot not in set(DeliverySlot):
        raise ValueError("Unsupported delivery slot")
    if day_offset == 0 and now_local and now_local.hour >= SLOT_END_HOUR[slot]:
        raise ValueError("The selected delivery slot has already passed today")
    return attempt_date


def validate_address(
    *,
    address_line: str,
    landmark: str,
    pincode: str,
    serviceable: bool | None,
) -> str:
    if not address_line.strip() or not landmark.strip():
        raise ValueError("Address line and landmark are required")
    if len(pincode) != 6 or not pincode.isascii() or not pincode.isdigit():
        raise ValueError("Pincode must contain six digits")
    if serviceable is None:
        raise LookupError("Pincode serviceability must be checked by the TMS")
    if not serviceable:
        raise ValueError("Pincode is not serviceable")
    return pincode


def process_turn(
    context: ConversationContext,
    turn: ExtractedTurn,
    *,
    today_in_tms_timezone: date,
    pincode_serviceable: bool | None = None,
    controls: CustomerControls | None = None,
    now_local: datetime | None = None,
) -> Decision:
    """Apply policy only. The caller persists this decision and owns any TMS call."""
    controls = controls or CustomerControls()
    if context.phase in {
        ConversationPhase.OPTED_OUT,
        ConversationPhase.RESOLVED,
        ConversationPhase.CLOSED_REFUSED,
        ConversationPhase.CLOSED_NO_RESPONSE,
    }:
        return Decision(context.phase, "conversation_closed")

    if controls.stop:
        context.phase = ConversationPhase.OPTED_OUT
        context.pending_action = None
        context.pending_outcome = None
        return Decision(
            context.phase,
            "opt_out_confirmed_once",
            record_opt_out=True,
            cancel_reminders=True,
        )

    if turn.intent == Intent.HUMAN:
        context.phase = ConversationPhase.ESCALATED
        return Decision(context.phase, "human_requested", escalate=True)

    if turn.abusive:
        context.phase = ConversationPhase.CLOSED_REFUSED
        return Decision(context.phase, "close_politely")

    if context.phase == ConversationPhase.AWAITING_CONFIRMATION:
        if controls.confirmed:
            context.phase = ConversationPhase.ACTION_PENDING
            return Decision(
                context.phase,
                "confirmed_action_ready",
                context.pending_action,
                dict(context.pending_outcome or {}),
            )
        if controls.rejected:
            context.phase = ConversationPhase.ACTIVE
            context.pending_action = None
            context.pending_outcome = None
            return Decision(context.phase, "ask_for_corrected_details")
        return Decision(context.phase, "repeat_confirmation_question")

    if turn.intent == Intent.NO_PROMISE:
        return Decision(context.phase, "no_promise")

    if context.reason == NdrReason.CUSTOMER_REFUSED:
        return _process_refusal(context, turn, today_in_tms_timezone, controls.confirmed)

    if turn.intent == Intent.REFUSE:
        context.phase = ConversationPhase.AWAITING_CONFIRMATION
        context.pending_action = ResolutionAction.RTO
        context.pending_outcome = {}
        return Decision(context.phase, "confirm_rto_request")

    if context.reason == NdrReason.COD_NOT_READY or turn.intent == Intent.PREPAID:
        if turn.intent != Intent.PREPAID:
            return Decision(context.phase, "offer_authorized_prepaid_flow")
        return _proposal(context, ResolutionAction.PREPAID, {}, controls.confirmed)

    if context.reason == NdrReason.ADDRESS_ISSUE or turn.intent == Intent.ADDRESS_CORRECTION:
        return _process_address(context, turn, pincode_serviceable, controls.confirmed)

    if turn.intent == Intent.REATTEMPT:
        if turn.day_offset is None or turn.slot is None:
            return Decision(ConversationPhase.RESOLVING, "ask_date_or_slot")
        try:
            attempt_date = validate_reattempt(turn.day_offset, turn.slot, today_in_tms_timezone, now_local)
        except ValueError:
            return Decision(ConversationPhase.RESOLVING, "ask_valid_date_or_slot")
        details = {"day_offset": turn.day_offset, "slot": turn.slot.value}
        # Store the resolved calendar date only as a domain result; the TMS adapter must
        # still apply its documented timezone and exact slot window contract.
        details["scheduled_date"] = attempt_date.isoformat()
        return _proposal(context, ResolutionAction.REATTEMPT, details, controls.confirmed)

    if context.redirect_count == 0:
        context.redirect_count = 1
        return Decision(context.phase, "redirect_to_delivery")
    context.phase = ConversationPhase.ESCALATED
    return Decision(context.phase, "human_requested", escalate=True)


def _process_address(
    context: ConversationContext,
    turn: ExtractedTurn,
    pincode_serviceable: bool | None,
    confirmed: bool,
) -> Decision:
    for key in ("address_line", "house_number", "landmark", "pincode"):
        value = getattr(turn, key)
        if value:
            context.collected[key] = value
    address_line = str(context.collected.get("address_line", ""))
    landmark = str(context.collected.get("landmark", ""))
    pincode = str(context.collected.get("pincode", ""))
    if not address_line:
        return Decision(ConversationPhase.RESOLVING, "ask_address_line")
    if not landmark:
        return Decision(ConversationPhase.RESOLVING, "ask_landmark")
    if not pincode:
        return Decision(ConversationPhase.RESOLVING, "ask_pincode")
    try:
        validate_address(
            address_line=address_line,
            landmark=landmark,
            pincode=pincode,
            serviceable=pincode_serviceable,
        )
    except LookupError:
        return Decision(ConversationPhase.RESOLVING, "check_pincode_serviceability")
    except ValueError:
        context.collected.pop("pincode", None)
        return Decision(ConversationPhase.RESOLVING, "ask_serviceable_valid_pincode")
    details: dict[str, str | int] = {
        "address_line": address_line,
        "landmark": landmark,
        "pincode": pincode,
    }
    house_number = context.collected.get("house_number")
    if house_number:
        details["house_number"] = str(house_number)
    return _proposal(context, ResolutionAction.ADDRESS_UPDATE, details, confirmed)


def _process_refusal(
    context: ConversationContext, turn: ExtractedTurn, today: date, confirmed: bool
) -> Decision:
    if turn.intent == Intent.REATTEMPT:
        if turn.day_offset is None or turn.slot is None:
            return Decision(ConversationPhase.RESOLVING, "ask_date_or_slot")
        try:
            validate_reattempt(turn.day_offset, turn.slot, today)
        except ValueError:
            return Decision(ConversationPhase.RESOLVING, "ask_valid_date_or_slot")
        return _proposal(
            context,
            ResolutionAction.REATTEMPT,
            {"day_offset": turn.day_offset, "slot": turn.slot.value},
            confirmed,
        )
    if turn.intent == Intent.HOUSEHOLD_ORDERED or turn.household_ordered is True:
        context.reason = NdrReason.CUSTOMER_NOT_REACHABLE
        return Decision(ConversationPhase.RESOLVING, "ask_re_attempt_preference")
    if turn.intent == Intent.HOUSEHOLD_NOT_ORDERED or turn.household_ordered is False:
        return _proposal(context, ResolutionAction.RTO, {}, confirmed)
    if turn.intent == Intent.REFUSE:
        context.phase = ConversationPhase.AWAITING_CONFIRMATION
        context.pending_action = ResolutionAction.RTO
        context.pending_outcome = {}
        return Decision(context.phase, "confirm_rto_request")
    if turn.intent == Intent.NEVER_ORDERED:
        return Decision(ConversationPhase.RESOLVING, "ask_if_household_member_ordered")
    return Decision(context.phase, "ask_if_household_member_ordered")


def _proposal(
    context: ConversationContext,
    action: ResolutionAction,
    details: dict[str, str | int],
    confirmed: bool,
) -> Decision:
    if confirmed:
        context.phase = ConversationPhase.ACTION_PENDING
        context.pending_action = action
        context.pending_outcome = details
        return Decision(context.phase, "confirmed_action_ready", action, details)
    context.phase = ConversationPhase.AWAITING_CONFIRMATION
    context.pending_action = action
    context.pending_outcome = details
    return Decision(context.phase, "confirm_proposed_outcome")


def no_response_decision(reminder_count: int) -> Decision:
    if reminder_count < 0:
        raise ValueError("reminder_count cannot be negative")
    if reminder_count == 0:
        return Decision(ConversationPhase.ACTIVE, "send_single_reminder")
    return Decision(ConversationPhase.ESCALATED, "escalate_after_reminder", escalate=True)


def may_send_outbound(*, opted_out: bool, owner_mode: str, sender: str) -> bool:
    if opted_out:
        return False
    if sender == "ai":
        return owner_mode == "ai"
    if sender == "human":
        return owner_mode == "human"
    return False
