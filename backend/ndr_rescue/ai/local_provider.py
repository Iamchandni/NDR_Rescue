import re
from datetime import date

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
        elif self._contains(text, "i never ordered", "never ordered", "maine order nahi", "à¤®à¥ˆà¤‚à¤¨à¥‡ à¤‘à¤°à¥à¤¡à¤° à¤¨à¤¹à¥€à¤‚", "à®¨à®¾à®©à¯ à®†à®°à¯à®Ÿà®°à¯ à®šà¯†à®¯à¯à®¯à®µà®¿à®²à¯à®²à¯ˆ"):
            intent = Intent.NEVER_ORDERED
        elif self._contains(text, "brother ordered", "someone at home ordered", "à¤­à¤¾à¤ˆ à¤¨à¥‡ à¤‘à¤°à¥à¤¡à¤°", "à®µà¯€à®Ÿà¯à®Ÿà®¿à®²à¯ à®†à®°à¯à®Ÿà®°à¯"):
            intent = Intent.HOUSEHOLD_ORDERED
        elif self._contains(text, "no one ordered", "nobody ordered", "kisi ne order nahi", "à¤•à¤¿à¤¸à¥€ à¤¨à¥‡ à¤¨à¤¹à¥€à¤‚", "à®¯à®¾à®°à¯à®®à¯ à®†à®°à¯à®Ÿà®°à¯ à®šà¯†à®¯à¯à®¯à®µà®¿à®²à¯à®²à¯ˆ"):
            intent = Intent.HOUSEHOLD_NOT_ORDERED
        elif self._contains(text, "address", "flat", "landmark", "pincode", "pin code", "address correction"):
            intent = Intent.ADDRESS_CORRECTION
        elif self._contains(text, "prepaid", "pay online", "payment link", "à¤‘à¤¨à¤²à¤¾à¤‡à¤¨ à¤­à¥à¤—à¤¤à¤¾à¤¨", "à®®à¯à®©à¯à®ªà®£à®®à¯"):
            intent = Intent.PREPAID
        elif self._contains(text, "human", "agent", "call me", "à¤‘à¤ªà¤°à¥‡à¤Ÿà¤°", "à®®à®©à®¿à®¤à®°à¯"):
            intent = Intent.HUMAN
        elif self._contains(text, "refund", "discount", "free delivery", "free shipping", "waiver"):
            intent = Intent.NO_PROMISE
        elif self._contains(text, "no", "don't want", "dont want", "refuse", "à®µà¯‡à®£à¯à®Ÿà®¾à®®à¯"):
            intent = Intent.REFUSE
        elif self._contains(
            text,
            "tomorrow",
            "today",
            "parso",
            "à¤ªà¤°à¤¸à¥‹à¤‚",
            "à¤•à¤²",
            "à®¨à®¾à®³à¯ˆ",
            "morning",
            "afternoon",
            "evening",
            "à®•à®¾à®²à¯ˆ",
            "à®®à®¾à®²à¯ˆ",
        ):
            intent = Intent.REATTEMPT
        elif reason == NdrReason.ADDRESS_ISSUE:
            intent = Intent.ADDRESS_CORRECTION
        elif reason == NdrReason.COD_NOT_READY:
            intent = Intent.PREPAID
        else:
            intent = Intent.UNKNOWN

        today_text = allowed_context.get("today")
        today = date.fromisoformat(today_text) if today_text else None
        day_offset = self._day_offset(text, today)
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
    def _day_offset(text: str, today: date | None = None) -> int | None:
        if today is not None:
            weekdays = (
                (0, ("monday", "somvar", "\u0938\u094b\u092e\u0935\u093e\u0930", "\u0ba4\u0bbf\u0b99\u0bcd\u0b95\u0bb3\u0bcd")),
                (1, ("tuesday", "mangalvar", "\u092e\u0902\u0917\u0932\u0935\u093e\u0930", "\u0b9a\u0bc6\u0bb5\u0bcd\u0bb5\u0bbe\u0baf\u0bcd")),
                (2, ("wednesday", "budhvar", "\u092c\u0941\u0927\u0935\u093e\u0930", "\u0baa\u0bc1\u0ba4\u0ba9\u0bcd")),
                (3, ("thursday", "guruwar", "\u0917\u0941\u0930\u0941\u0935\u093e\u0930", "\u0bb5\u0bbf\u0baf\u0bbe\u0bb4\u0ba9\u0bcd")),
                (4, ("friday", "shukravar", "\u0936\u0941\u0915\u094d\u0930\u0935\u093e\u0930", "\u0bb5\u0bc6\u0bb3\u0bcd\u0bb3\u0bbf")),
                (5, ("saturday", "shanivar", "\u0936\u0928\u093f\u0935\u093e\u0930", "\u0b9a\u0ba9\u0bbf")),
                (6, ("sunday", "ravivar", "\u0930\u0935\u093f\u0935\u093e\u0930", "\u0b9e\u0bbe\u0baf\u0bbf\u0bb1\u0bc1")),
            )
            for weekday, words in weekdays:
                if any(word in text for word in words):
                    return (weekday - today.weekday()) % 7
        if re.search(r"\b(today|aaj)\b|à¤†à¤œ|à®‡à®©à¯à®±à¯", text):
            return 0
        if re.search(r"\b(tomorrow|kal)\b|à¤•à¤²|à®¨à®¾à®³à¯ˆ", text):
            return 1
        if re.search(r"\b(day after tomorrow|parso)\b|à¤ªà¤°à¤¸à¥‹à¤‚|à®¨à®¾à®³à¯ˆ à®®à®±à¯à®¨à®¾à®³à¯", text):
            return 2
        if re.search(r"\b(3 days?|three days?)\b|à¤¤à¥€à¤¨ à¤¦à¤¿à¤¨|à®®à¯‚à®©à¯à®±à¯ à®¨à®¾à®Ÿà¯à®•à®³à¯", text):
            return 3
        return None

    @staticmethod
    def _slot(text: str) -> DeliverySlot | None:
        if re.search(r"\b(morning|subah)\b|à¤¸à¥à¤¬à¤¹|à®•à®¾à®²à¯ˆ", text):
            return DeliverySlot.MORNING
        if re.search(r"\b(afternoon|dopahar)\b|à¤¦à¥‹à¤ªà¤¹à¤°|à®®à®¤à®¿à®¯à®®à¯", text):
            return DeliverySlot.AFTERNOON
        if re.search(r"\b(evening|shaam)\b|à¤¶à¤¾à¤®|à®®à®¾à®²à¯ˆ", text):
            return DeliverySlot.EVENING
        return None





