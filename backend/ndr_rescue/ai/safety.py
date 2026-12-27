import re
from dataclasses import dataclass, field


PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w)")
PINCODE_PATTERN = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
ADDRESS_CONTEXT_PATTERN = re.compile(
    r"(?i)(?:\baddress\b|\u092a\u0924\u093e|\u0bae\u0bc1\u0b95\u0bb5\u0bb0\u0bbf)"
    r"\s*(?:is|:|\u0939\u0948)?\s*([^.!?;\n]{4,}?)"
    r"(?=\s*(?:pincode|pin|\u092a\u093f\u0928\u0915\u094b\u0921)\b|[.!?;\n]|$)"
)
ADDRESS_CUE_PATTERN = re.compile(
    r"(?i)\b(?:flat|apartment|apt\.?|house(?:\s*(?:no|number))?|h\.?\s*no\.?|"
    r"plot|street|road|sector|lane|landmark|near|\u092e\u0915\u093e\u0928|\u0918\u0930|"
    r"\u092b\u094d\u0932\u0948\u091f|\u092a\u094d\u0932\u0949\u091f|\u0938\u0921\u093c\u0915|"
    r"\u0917\u0932\u0940|\u0928\u091c\u093c\u0926\u0940\u0915|\u092a\u093e\u0938|"
    r"\u0bb5\u0bc0\u0b9f\u0bc1|\u0baa\u0bbf\u0bb3\u0bbe\u0b9f\u0bcd|"
    r"\u0ba4\u0bc6\u0bb0\u0bc1|\u0b9a\u0bbe\u0bb2\u0bc8|\u0b85\u0bb0\u0bc1\u0b95\u0bbf\u0bb2\u0bcd)"
    r"\b[^.!?;\n]*?(?=\s*(?:pincode|pin|\u092a\u093f\u0928\u0915\u094b\u0921)\b|[.!?;\n]|$)"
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
            r"(?i)(?:\b(?:pincode|pin\s*code|pin)\b|\u092a\u093f\u0928\u0915\u094b\u0921|"
            r"\u0b85\u0b9e\u0bcd\u0b9a\u0bb2\u0bcd\s*\u0b95\u0bc1\u0bb1\u0bbf\u0baf\u0bc0\u0b9f\u0bc1)"
            r"\s*[:#-]?\s*([1-9]\d{5})\b",
            text,
        ) or PINCODE_PATTERN.search(text)
        pincode = pin_match.group(1) if pin_match and pin_match.lastindex else (pin_match.group(0) if pin_match else None)
        landmark_match = re.search(
            r"(?i)(?:\b(?:near|landmark(?:\s+is|\s*:)?|close to|nearby|ke paas|ke pass|"
            r"paas|nazdeek)\b|\u0928\u091c\u093c\u0926\u0940\u0915|\u0915\u0947\s*\u092a\u093e\u0938|"
            r"\u0932\u0948\u0902\u0921\u092e\u093e\u0930\u094d\u0915|\u092c\u0917\u0932\s*\u092e\u0947\u0902|"
            r"\u0938\u093e\u092e\u0928\u0947|\u0b85\u0bb0\u0bc1\u0b95\u0bbf\u0bb2\u0bcd|"
            r"\u0b85\u0bb0\u0bc1\u0b95\u0bc7|\u0b85\u0b9f\u0bc8\u0baf\u0bbe\u0bb3\u0bae\u0bcd|"
            r"\u0baa\u0b95\u0bcd\u0b95\u0ba4\u0bcd\u0ba4\u0bbf\u0bb2\u0bcd|"
            r"\u0b8e\u0ba4\u0bbf\u0bb0\u0bbf\u0bb2\u0bcd)\s+(.+?)"
            r"(?=\s*,?\s*(?:pincode|pin\s*code|pin|\u092a\u093f\u0928\u0915\u094b\u0921)\b|[.!?;\n]|$)",
            text,
        )
        landmark = landmark_match.group(1).strip(" ,.;") if landmark_match else None
        address_match = re.search(
            r"(?i)(?:\baddress\b|\u092a\u0924\u093e|\u0bae\u0bc1\u0b95\u0bb5\u0bb0\u0bbf)"
            r"\s*(?:is|:|\u0939\u0948)?\s*(.+?)"
            r"(?=\s*,?\s*(?:pincode|pin\s*code|pin|\u092a\u093f\u0928\u0915\u094b\u0921)\b|[.!?;\n]|$)",
            text,
        )
        address_line = address_match.group(1).strip(" ,.;") if address_match else None
        cue_match = ADDRESS_CUE_PATTERN.search(text)
        if cue_match:
            candidate = cue_match.group(0)
            candidate = re.split(
                r"(?i)\b(?:near|landmark|ke paas|ke pass|paas|nazdeek)\b|"
                r"\u0928\u091c\u093c\u0926\u0940\u0915|\u0915\u0947\s*\u092a\u093e\u0938|"
                r"\u0b85\u0bb0\u0bc1\u0b95\u0bbf\u0bb2\u0bcd|\u0b85\u0bb0\u0bc1\u0b95\u0bc7",
                candidate,
                maxsplit=1,
            )[0]
            address_line = candidate.strip(" ,.;")
        house_match = re.search(
            r"(?i)(?:\b(?:flat|apartment|apt\.?|house(?:\s*(?:no|number))?|h\.?\s*no\.?|plot)\b|"
            r"\u092e\u0915\u093e\u0928\s*(?:\u0928\u0902\.?|\u0928\u0902\u092c\u0930)?|"
            r"\u0918\u0930\s*(?:\u0928\u0902\.?|\u0928\u0902\u092c\u0930)?|"
            r"\u0bb5\u0bc0\u0b9f\u0bcd\u0b9f\u0bc1\s*\u0b8e\u0ba3\u0bcd)\s*([#\w/-]+)",
            address_line or text,
        )
        house_number = house_match.group(1).strip("#/-") if house_match else None
        return LocalSensitiveFields(address_line, house_number, landmark, pincode)
