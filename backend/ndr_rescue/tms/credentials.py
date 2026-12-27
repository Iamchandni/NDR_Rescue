from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ndr_rescue.config import get_settings
from ndr_rescue.models import TmsCredential
from ndr_rescue.security import MessageCipher


def _cipher() -> MessageCipher:
    return MessageCipher(get_settings().message_encryption_key.get_secret_value())


def store_mock_credential(session: Session, tenant_id: str, api_key: str) -> None:
    ciphertext = _cipher().encrypt(api_key, associated_data=f"tms-key:{tenant_id}".encode())
    credential = session.scalar(
        select(TmsCredential).where(TmsCredential.tenant_id == tenant_id).with_for_update()
    )
    if credential is None:
        credential = TmsCredential(tenant_id=tenant_id, mode="mock", api_key_ciphertext=ciphertext)
        session.add(credential)
    else:
        credential.mode = "mock"
        credential.api_key_ciphertext = ciphertext


def load_api_key(session: Session, tenant_id: str) -> str:
    credential = session.scalar(
        select(TmsCredential).where(TmsCredential.tenant_id == tenant_id)
    )
    if credential is None or credential.mode != "mock":
        raise LookupError("Local mock TMS credential is not configured")
    credential.last_used_at = datetime.now(timezone.utc)
    return _cipher().decrypt(
        credential.api_key_ciphertext,
        associated_data=f"tms-key:{tenant_id}".encode(),
    )
