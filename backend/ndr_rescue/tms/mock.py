import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from ndr_rescue.domain.conversation import DeliverySlot
from ndr_rescue.identity import customer_identity_hash


@dataclass(frozen=True)
class MockNdr:
    ndr_id: str
    awb: str
    brand: str
    reason_code: str
    city: str
    attempted_at: str
    preferred_language: str | None = None
    customer_identity_hash: str = ""
    identity_token: str = field(default="", repr=False, compare=False)


@dataclass
class MockTmsAdapter:
    """Local contract test double. It is never presented as Dellivery's live API."""

    events: dict[str, MockNdr]
    serviceable_pincodes: set[str] = field(default_factory=set)
    page_size: int = 50
    _operations: dict[tuple[str, str], dict] = field(default_factory=dict, repr=False)
    _optouts: set[tuple[str, str]] = field(default_factory=set, repr=False)

    @classmethod
    def from_jsonl(
        cls,
        path: Path,
        serviceable_pincodes: set[str] | None = None,
        identity_hmac_secret: str = "",
    ) -> "MockTmsAdapter":
        if not identity_hmac_secret:
            raise ValueError("CUSTOMER_IDENTITY_HMAC_KEY is required in mock mode")
        events: dict[str, MockNdr] = {}
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                phone = str(row["customer"]["phone"])
                record = MockNdr(
                    ndr_id=str(row["ndr_id"]),
                    awb=str(row["awb"]),
                    brand=str(row["brand"]),
                    reason_code=str(row["reason_code"]),
                    city=str(row["address"]["city"]),
                    attempted_at=str(row["attempted_at"]),
                    preferred_language=(
                        str(row["customer"]["preferred_language"])
                        if row["customer"].get("preferred_language")
                        else None
                    ),
                    identity_token=customer_identity_hash("mock-seed", phone, identity_hmac_secret),
                )
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"Invalid local NDR seed row {line_number}") from exc
            events[record.awb] = record
        return cls(events, serviceable_pincodes or set())

    @staticmethod
    def tenant_for_api_key(api_key: str) -> str:
        if not api_key:
            raise ValueError("TMS API key is required")
        return "mock-" + hashlib.sha256(api_key.encode()).hexdigest()[:20]

    async def get_ndr_by_awb(self, api_key: str, awb: str) -> MockNdr | None:
        tenant = self.tenant_for_api_key(api_key)
        record = self.events.get(awb)
        if record is None:
            return None
        identity_hash = customer_identity_hash(tenant, record.identity_token, api_key)
        return replace(record, customer_identity_hash=identity_hash)

    async def list_ndrs(self, api_key: str, page: int) -> list[MockNdr]:
        tenant = self.tenant_for_api_key(api_key)
        if page < 1:
            raise ValueError("page must be positive")
        values = list(self.events.values())
        start = (page - 1) * self.page_size
        return [
            replace(
                record,
                customer_identity_hash=customer_identity_hash(
                    tenant, record.identity_token, api_key
                ),
            )
            for record in values[start : start + self.page_size]
        ]

    async def is_pincode_serviceable(self, api_key: str, pincode: str) -> bool | None:
        self.tenant_for_api_key(api_key)
        if not self.serviceable_pincodes:
            return None
        return pincode in self.serviceable_pincodes

    async def create_reattempt(
        self, api_key: str, awb: str, attempt_date: date, slot: DeliverySlot, idempotency_key: str
    ) -> dict:
        return await self._write(
            api_key,
            idempotency_key,
            "reattempt",
            awb,
            {"date": attempt_date.isoformat(), "slot": slot.value},
        )

    async def update_address(
        self, api_key: str, awb: str, details: dict[str, str], idempotency_key: str
    ) -> dict:
        pincode = details.get("pincode", "")
        if await self.is_pincode_serviceable(api_key, pincode) is not True:
            raise ValueError("mock refuses address updates without configured serviceability")
        return await self._write(api_key, idempotency_key, "address_update", awb, details)

    async def start_prepaid(self, api_key: str, awb: str, idempotency_key: str) -> dict:
        return await self._write(api_key, idempotency_key, "prepaid", awb, {})

    async def confirm_rto(self, api_key: str, awb: str, idempotency_key: str) -> dict:
        return await self._write(api_key, idempotency_key, "rto", awb, {})

    async def opt_out(self, api_key: str, awb: str, idempotency_key: str) -> dict:
        tenant = self.tenant_for_api_key(api_key)
        self._optouts.add((tenant, awb))
        return await self._write(api_key, idempotency_key, "opt_out", awb, {})

    async def reconcile(
        self,
        api_key: str,
        idempotency_key: str,
        *,
        awb: str | None = None,
        action: str | None = None,
        details: dict | None = None,
    ) -> dict | None:
        tenant = self.tenant_for_api_key(api_key)
        return self._operations.get((tenant, idempotency_key))

    async def _write(
        self,
        api_key: str,
        idempotency_key: str,
        operation: str,
        target: str,
        details: dict,
    ) -> dict:
        tenant = self.tenant_for_api_key(api_key)
        if not idempotency_key:
            raise ValueError("mock writes require an idempotency key")
        key = (tenant, idempotency_key)
        if key in self._operations:
            return self._operations[key]
        result = {
            "verified": True,
            "operation": operation,
            "target": target,
            "details": dict(details),
            "reference": f"MOCK-{len(self._operations) + 1:08d}",
        }
        self._operations[key] = result
        return result
