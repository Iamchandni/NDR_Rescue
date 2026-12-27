from datetime import date
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ndr_rescue.domain.conversation import (
    ConversationContext,
    Decision,
    ExtractedTurn,
    LanguageUnderstandingProvider,
    process_turn,
)


class TurnState(TypedDict, total=False):
    message: str
    reason_code: str
    conversation_phase: str
    prior_language: str | None
    address_field: str | None
    today: date
    now_local: Any
    context: ConversationContext
    controls: Any
    provider: LanguageUnderstandingProvider
    adapter: Any
    api_key: str
    turn: ExtractedTurn
    pincode_serviceable: bool | None
    decision: Decision


async def _extract(state: TurnState) -> dict[str, ExtractedTurn]:
    from ndr_rescue.ai.service import SafeLanguageUnderstanding

    result = await SafeLanguageUnderstanding(state["provider"]).extract(
        state["message"],
        reason_code=state["reason_code"],
        conversation_phase=state["conversation_phase"],
        prior_language=state.get("prior_language"),
        today=state["today"],
        address_field=state.get("address_field"),
    )
    return {"turn": result}


async def _serviceability(state: TurnState) -> dict[str, bool | None]:
    pincode = state["turn"].pincode
    result = (
        await state["adapter"].is_pincode_serviceable(state["api_key"], pincode)
        if pincode
        else None
    )
    return {"pincode_serviceable": result}


def _policy(state: TurnState) -> dict[str, Decision]:
    result = process_turn(
        state["context"],
        state["turn"],
        today_in_tms_timezone=state["today"],
        pincode_serviceable=state.get("pincode_serviceable"),
        controls=state["controls"],
        now_local=state.get("now_local"),
    )
    return {"decision": result}


_builder = StateGraph(TurnState)
_builder.add_node("extract", _extract)
_builder.add_node("serviceability", _serviceability)
_builder.add_node("policy", _policy)
_builder.add_edge(START, "extract")
_builder.add_edge("extract", "serviceability")
_builder.add_edge("serviceability", "policy")
_builder.add_edge("policy", END)
turn_workflow = _builder.compile()
