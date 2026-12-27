from typing import Protocol


class MessageChannel(Protocol):
    async def send(
        self,
        *,
        tenant_id: str,
        customer_identity_hash: str | None,
        text: str,
        idempotency_key: str,
    ) -> str: ...


class MockMessageChannel:
    """Local sink: records only delivery keys and never contacts a customer."""

    def __init__(self) -> None:
        self._sent: dict[tuple[str, str], str] = {}

    async def send(
        self,
        *,
        tenant_id: str,
        customer_identity_hash: str | None,
        text: str,
        idempotency_key: str,
    ) -> str:
        del customer_identity_hash, text
        key = (tenant_id, idempotency_key)
        if key not in self._sent:
            self._sent[key] = f"MOCK-MESSAGE-{len(self._sent) + 1:08d}"
        return self._sent[key]
