from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ndr_rescue.config import get_settings
from ndr_rescue.models import TmsCredential
from ndr_rescue.security import MessageCipher


def _cipher() -> MessageCipher:
    return MessageCipher(get_settings().message_encryption_key.get_secret_value())


def store_tms_credential(session: Session, tenant_id: str, api_key: str, mode: str) -> None:
    ciphertext = _cipher().encrypt(api_key, associated_data=f"tms-key:{tenant_id}".encode())
    credential = session.scalar(
        select(TmsCredential).where(TmsCredential.tenant_id == tenant_id).with_for_update()
    )
    if credential is None:
        credential = TmsCredential(tenant_id=tenant_id, mode=mode, api_key_ciphertext=ciphertext)
        session.add(credential)
    else:
        credential.mode = mode
        credential.api_key_ciphertext = ciphertext


def store_mock_credential(session: Session, tenant_id: str, api_key: str) -> None:
    store_tms_credential(session, tenant_id, api_key, "mock")


def load_api_key(session: Session, tenant_id: str, expected_mode: str | None = None) -> str:
    credential = session.scalar(
        select(TmsCredential).where(TmsCredential.tenant_id == tenant_id)
    )
    if credential is None or (expected_mode is not None and credential.mode != expected_mode):
        raise LookupError("TMS credential is not configured for this mode")
    credential.last_used_at = datetime.now(timezone.utc)
    return _cipher().decrypt(
        credential.api_key_ciphertext,
        associated_data=f"tms-key:{tenant_id}".encode(),
    )
