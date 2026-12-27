import re
from dataclasses import dataclass, field


PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w)")
PINCODE_PATTERN = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
ADDRESS_CONTEXT_PATTERN = re.compile(
    r"(?i)\baddress\b\s*(?:is|:)?\s*([^.!?;\n]{4,}?)(?=\s*(?:pincode|pin)\b|[.!?;\n]|$)"
)
ADDRESS_CUE_PATTERN = re.compile(
    r"(?i)\b(?:flat|apartment|apt\.?|house(?:\s*(?:no|number))?|h\.?\s*no\.?|"
    r"plot|street|road|sector|lane|landmark|near)\b[^.!?;\n]*?"
    r"(?=\s*(?:pincode|pin)\b|[.!?;\n]|$)"
)
NAME_PATTERN = re.compile(
    r"(?i)\b(?:my name is|name is|i am|i'm|this is)\s+([A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,2})"
)
CAPITALIZED_NAME_PATTERN = re.compile(r"(?<!\w)(?:[A-Z][a-z'-]+\s+){1,2}[A-Z][a-z'-]+(?!\w)")


@dataclass(frozen=True)
class MaskedText:
    text: str
    _private_values: dict[str, str] = field(repr=False)

    def restore(self, value: str | None) -> str | None:
        if value is None:
            return None
        restored = value
        for _ in range(len(self._private_values) + 1):
            previous = restored
            for token, original in self._private_values.items():
                restored = restored.replace(token, original)
            if restored == previous:
                break
        return restored


@dataclass(frozen=True)
class LocalSensitiveFields:
    address_line: str | None = None
    house_number: str | None = None
    landmark: str | None = None
    pincode: str | None = None


class PiiMasker:
    """Mask common Indian contact/address patterns before any external AI call.

    Placeholder mappings stay in process and are never included in provider context or
    logs. This is deliberately conservative; address and language-specific names need
    ongoing coverage against the supported input corpus.
    """

    def mask(self, text: str) -> MaskedText:
        private_values: dict[str, str] = {}
        counters: dict[str, int] = {}

        def replace_match(
            match: re.Match[str], kind: str, original: str | None = None
        ) -> str:
            counters[kind] = counters.get(kind, 0) + 1
            token = f"[{kind}_{counters[kind]}]"
            private_values[token] = original if original is not None else match.group(0)
            return token

        masked = EMAIL_PATTERN.sub(lambda match: replace_match(match, "EMAIL"), text)
        masked = PHONE_PATTERN.sub(lambda match: replace_match(match, "PHONE"), masked)
        masked = PINCODE_PATTERN.sub(lambda match: replace_match(match, "PINCODE"), masked)
        masked = ADDRESS_CONTEXT_PATTERN.sub(
            lambda match: match.group(0).replace(
                match.group(1), replace_match(match, "ADDRESS", match.group(1)), 1
            ),
            masked,
        )
        masked = ADDRESS_CUE_PATTERN.sub(lambda match: replace_match(match, "ADDRESS"), masked)
        masked = NAME_PATTERN.sub(
            lambda match: match.group(0).replace(
                match.group(1), replace_match(match, "NAME", match.group(1)), 1
            ),
            masked,
        )
        masked = CAPITALIZED_NAME_PATTERN.sub(
            lambda match: replace_match(match, "NAME"), masked
        )
        return MaskedText(masked, private_values)

    def extract_sensitive_fields_locally(self, text: str) -> LocalSensitiveFields:
        """Extract common address structure locally so raw details need not reach a provider."""
        pin_match = re.search(
            r"(?i)\b(?:pincode|pin\s*code|pin)\s*[:#-]?\s*([1-9]\d{5})\b", text
        ) or PINCODE_PATTERN.search(text)
        pincode = pin_match.group(1) if pin_match and pin_match.lastindex else (pin_match.group(0) if pin_match else None)
        landmark_match = re.search(
            r"(?i)\b(?:near|landmark(?:\s+is|\s*:)?|close to)\s+(.+?)(?=\s*,?\s*(?:pincode|pin\s*code|pin)\b|[.!?;\n]|$)",
            text,
        )
        landmark = landmark_match.group(1).strip(" ,.;") if landmark_match else None
        address_match = re.search(
            r"(?i)\baddress\b\s*(?:is|:)?\s*(.+?)(?=\s*,?\s*(?:pincode|pin\s*code|pin)\b|[.!?;\n]|$)",
            text,
        )
        address_line = address_match.group(1).strip(" ,.;") if address_match else None
        cue_match = ADDRESS_CUE_PATTERN.search(text)
        if cue_match:
            candidate = cue_match.group(0)
            candidate = re.split(r"(?i)\b(?:near|landmark)\b", candidate, maxsplit=1)[0]
            address_line = candidate.strip(" ,.;")
        house_match = re.search(
            r"(?i)\b(?:flat|apartment|apt\.?|house(?:\s*(?:no|number))?|h\.?\s*no\.?|plot)\s*([#\w/-]+)",
            address_line or text,
        )
        house_number = house_match.group(1).strip("#/-") if house_match else None
        return LocalSensitiveFields(address_line, house_number, landmark, pincode)
