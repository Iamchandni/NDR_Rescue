import hashlib
import hmac


def customer_identity_hash(tenant_id: str, canonical_identity: str, secret: str) -> str:
    """HMAC identity before persistence; caller supplies a canonical phone/identity."""
    if not tenant_id or not canonical_identity or not secret:
        raise ValueError("tenant, canonical identity, and HMAC secret are required")
    message = f"{tenant_id}\0{canonical_identity}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
