from datetime import date

from ndr_rescue.ai.safety import PiiMasker
from ndr_rescue.domain.conversation import ExtractedTurn, Intent, LanguageUnderstandingProvider


class SafeLanguageUnderstanding:
    """Only sends masked text and a small allowlisted context to the provider."""

    def __init__(self, provider: LanguageUnderstandingProvider, masker: PiiMasker | None = None):
        self.provider = provider
        self.masker = masker or PiiMasker()

    async def extract(
        self,
        message: str,
        *,
        reason_code: str,
        conversation_phase: str,
        prior_language: str | None,
        today: date | None = None,
        address_field: str | None = None,
    ) -> ExtractedTurn:
        masked = self.masker.mask(message)
        local_fields = self.masker.extract_sensitive_fields_locally(message)
        if address_field == "address_line" and not local_fields.address_line:
            local_fields = local_fields.__class__(
                address_line=message.strip(),
                house_number=local_fields.house_number,
                landmark=local_fields.landmark,
                pincode=local_fields.pincode,
            )
        elif address_field == "landmark" and not local_fields.landmark:
            local_fields = local_fields.__class__(
                address_line=local_fields.address_line,
                house_number=local_fields.house_number,
                landmark=message.strip(),
                pincode=local_fields.pincode,
            )
        address_collection = reason_code == "ADDRESS_ISSUE"
        address_in_message = any(
            (local_fields.address_line, local_fields.house_number, local_fields.landmark, local_fields.pincode)
        )
        provider_context = {
            "reason_code": reason_code,
            "conversation_phase": conversation_phase,
            "prior_language": prior_language,
            "today": today.isoformat() if today else None,
        }
        if address_collection or address_in_message:
            extracted = ExtractedTurn(
                language=self._local_language(message, prior_language),
                intent=Intent.ADDRESS_CORRECTION,
            )
        else:
            extracted = await self.provider.extract(masked.text, provider_context)
        return extracted.model_copy(
            update={
                "address_line": local_fields.address_line,
                "house_number": local_fields.house_number,
                "landmark": local_fields.landmark,
                "pincode": local_fields.pincode,
            }
        )

    @staticmethod
    def _local_language(message: str, prior: str | None) -> str:
        if any("\u0b80" <= char <= "\u0bff" for char in message):
            return "ta"
        if any("\u0900" <= char <= "\u097f" for char in message):
            return "hi"
        return prior if prior in {"en", "hi", "hinglish", "ta"} else "en"
