import base64
import binascii
import secrets
from dataclasses import dataclass
from typing import Annotated

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ndr_rescue.config import get_settings

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str
    tenant_id: str


def _token_records() -> list[tuple[str, str, str, str]]:
    raw = get_settings().ops_tokens.get_secret_value()
    records = []
    for item in raw.split(";"):
        if not item:
            continue
        parts = item.split("|", maxsplit=3)
        if len(parts) != 4 or not all(parts):
            raise RuntimeError("OPS_TOKENS entries must use token|role|subject|tenant format")
        records.append((parts[0], parts[1], parts[2], parts[3]))
    return records


def current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    for token, role, subject, tenant_id in _token_records():
        if secrets.compare_digest(credentials.credentials, token):
            return Principal(subject=subject, role=role, tenant_id=tenant_id)
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")


def require_roles(*roles: str):
    def dependency(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        if principal.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return principal

    return dependency


class MessageCipher:
    """Versioned AES-GCM message protection. No plaintext fallback is allowed."""

    prefix = b"v1:"

    def __init__(self, encoded_key: str):
        if not encoded_key:
            raise RuntimeError("MESSAGE_ENCRYPTION_KEY is required for message storage")
        try:
            key = base64.urlsafe_b64decode(encoded_key + "=" * (-len(encoded_key) % 4))
        except (ValueError, binascii.Error) as exc:
            raise ValueError("MESSAGE_ENCRYPTION_KEY must be URL-safe base64") from exc
        if len(key) != 32:
            raise ValueError("MESSAGE_ENCRYPTION_KEY must decode to exactly 32 bytes")
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str, *, associated_data: bytes) -> bytes:
        import os

        nonce = os.urandom(12)
        return self.prefix + nonce + self._aead.encrypt(nonce, plaintext.encode("utf-8"), associated_data)

    def decrypt(self, ciphertext: bytes, *, associated_data: bytes) -> str:
        if not ciphertext.startswith(self.prefix) or len(ciphertext) < len(self.prefix) + 12 + 16:
            raise ValueError("Unsupported or malformed encrypted message")
        nonce_start = len(self.prefix)
        nonce = ciphertext[nonce_start : nonce_start + 12]
        try:
            raw = self._aead.decrypt(nonce, ciphertext[nonce_start + 12 :], associated_data)
        except InvalidTag as exc:
            raise ValueError("Encrypted message authentication failed") from exc
        return raw.decode("utf-8")
