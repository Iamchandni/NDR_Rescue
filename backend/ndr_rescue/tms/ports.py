from datetime import date
from typing import Protocol

from ndr_rescue.domain.conversation import DeliverySlot


class NdrRecord(Protocol):
    ndr_id: str
    awb: str
    brand: str
    reason_code: str
    city: str
    attempted_at: str
    customer_identity_hash: str


class TmsPort(Protocol):
    async def get_ndr_by_awb(self, api_key: str, awb: str) -> NdrRecord | None: ...

    async def list_ndrs(self, api_key: str, page: int) -> list[NdrRecord]: ...

    async def is_pincode_serviceable(self, api_key: str, pincode: str) -> bool | None: ...

    async def create_reattempt(
        self, api_key: str, awb: str, attempt_date: date, slot: DeliverySlot, idempotency_key: str
    ) -> dict: ...

    async def update_address(
        self, api_key: str, awb: str, details: dict[str, str], idempotency_key: str
    ) -> dict: ...

    async def start_prepaid(self, api_key: str, awb: str, idempotency_key: str) -> dict: ...

    async def confirm_rto(self, api_key: str, awb: str, idempotency_key: str) -> dict: ...

    async def opt_out(self, api_key: str, awb: str, idempotency_key: str) -> dict: ...

    async def reconcile(
        self,
        api_key: str,
        idempotency_key: str,
        *,
        awb: str | None = None,
        action: str | None = None,
        details: dict | None = None,
    ) -> dict | None: ...
