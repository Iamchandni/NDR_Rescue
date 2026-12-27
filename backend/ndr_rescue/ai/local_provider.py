import re

from ndr_rescue.domain.conversation import (
    DeliverySlot,
    ExtractedTurn,
    Intent,
    LanguageUnderstandingProvider,
    NdrReason,
    detect_customer_controls,
)

DEVANAGARI = re.compile(r"[\u0900-\u097f]")
TAMIL = re.compile(r"[\u0b80-\u0bff]")
ADDRESS_TOKEN = re.compile(r"\[ADDRESS_\d+\]")
PIN_TOKEN = re.compile(r"\[PINCODE_\d+\]")


class RuleBasedLocalProvider(LanguageUnderstandingProvider):
    """A deliberately limited local substitute, never a production language model."""

    async def extract(self, masked_message: str, allowed_context: dict) -> ExtractedTurn:
        text = masked_message.casefold()
        reason = NdrReason(allowed_context["reason_code"])
        prior_language = allowed_context.get("prior_language")
        language = self._language(text, prior_language)

        if detect_customer_controls(masked_message).confirmed:
            intent = Intent.CONFIRM
        elif self._contains(text, "i never ordered", "never ordered", "maine order nahi", "मैंने ऑर्डर नहीं", "நான் ஆர்டர் செய்யவில்லை"):
            intent = Intent.NEVER_ORDERED
        elif self._contains(text, "brother ordered", "someone at home ordered", "भाई ने ऑर्डर", "வீட்டில் ஆர்டர்"):
            intent = Intent.HOUSEHOLD_ORDERED
        elif self._contains(text, "no one ordered", "nobody ordered", "kisi ne order nahi", "किसी ने नहीं", "யாரும் ஆர்டர் செய்யவில்லை"):
            intent = Intent.HOUSEHOLD_NOT_ORDERED
        elif self._contains(text, "address", "flat", "landmark", "pincode", "pin code", "address correction"):
            intent = Intent.ADDRESS_CORRECTION
        elif self._contains(text, "prepaid", "pay online", "payment link", "ऑनलाइन भुगतान", "முன்பணம்"):
            intent = Intent.PREPAID
        elif self._contains(text, "human", "agent", "call me", "ऑपरेटर", "மனிதர்"):
            intent = Intent.HUMAN
        elif self._contains(text, "no", "don't want", "dont want", "refuse", "வேண்டாம்"):
            intent = Intent.REFUSE
        elif self._contains(
            text,
            "tomorrow",
            "today",
            "parso",
            "परसों",
            "कल",
            "நாளை",
            "morning",
            "afternoon",
            "evening",
            "காலை",
            "மாலை",
        ):
            intent = Intent.REATTEMPT
        elif reason == NdrReason.ADDRESS_ISSUE:
            intent = Intent.ADDRESS_CORRECTION
        elif reason == NdrReason.COD_NOT_READY:
            intent = Intent.PREPAID
        else:
            intent = Intent.UNKNOWN

        day_offset = self._day_offset(text)
        slot = self._slot(text)
        address = ADDRESS_TOKEN.search(masked_message)
        pincode = PIN_TOKEN.search(masked_message)
        return ExtractedTurn(
            language=language,
            intent=intent,
            day_offset=day_offset,
            slot=slot,
            address_line=address.group(0) if address else None,
            pincode=pincode.group(0) if pincode else None,
            household_ordered=(intent == Intent.HOUSEHOLD_ORDERED)
            if intent in {Intent.HOUSEHOLD_ORDERED, Intent.HOUSEHOLD_NOT_ORDERED}
            else None,
        )

    @staticmethod
    def _contains(text: str, *phrases: str) -> bool:
        return any(phrase.casefold() in text for phrase in phrases)

    @staticmethod
    def _language(text: str, prior: str | None) -> str:
        if TAMIL.search(text):
            return "ta"
        if DEVANAGARI.search(text):
            return "hi"
        if re.search(r"\b(haan|han|nahi|nahin|ghar|kal|parso|theek|sahi)\b", text):
            return "hinglish"
        return prior if prior in {"en", "hi", "hinglish", "ta"} else "en"

    @staticmethod
    def _day_offset(text: str) -> int | None:
        if re.search(r"\b(today|aaj)\b|आज|இன்று", text):
            return 0
        if re.search(r"\b(tomorrow|kal)\b|कल|நாளை", text):
            return 1
        if re.search(r"\b(day after tomorrow|parso)\b|परसों|நாளை மறுநாள்", text):
            return 2
        if re.search(r"\b(3 days?|three days?)\b|तीन दिन|மூன்று நாட்கள்", text):
            return 3
        return None

    @staticmethod
    def _slot(text: str) -> DeliverySlot | None:
        if re.search(r"\b(morning|subah)\b|सुबह|காலை", text):
            return DeliverySlot.MORNING
        if re.search(r"\b(afternoon|dopahar)\b|दोपहर|மதியம்", text):
            return DeliverySlot.AFTERNOON
        if re.search(r"\b(evening|shaam)\b|शाम|மாலை", text):
            return DeliverySlot.EVENING
        return None
