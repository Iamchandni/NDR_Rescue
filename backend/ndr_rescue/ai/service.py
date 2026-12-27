from ndr_rescue.ai.safety import PiiMasker
from ndr_rescue.domain.conversation import ExtractedTurn, LanguageUnderstandingProvider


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
    ) -> ExtractedTurn:
        masked = self.masker.mask(message)
        provider_context = {
            "reason_code": reason_code,
            "conversation_phase": conversation_phase,
            "prior_language": prior_language,
        }
        extracted = await self.provider.extract(masked.text, provider_context)
        local_fields = self.masker.extract_sensitive_fields_locally(message)
        return extracted.model_copy(
            update={
                "address_line": local_fields.address_line or masked.restore(extracted.address_line),
                "house_number": local_fields.house_number or masked.restore(extracted.house_number),
                "landmark": local_fields.landmark or masked.restore(extracted.landmark),
                "pincode": local_fields.pincode or masked.restore(extracted.pincode),
            }
        )
