"""Dellivery TMS adapter backed by the verified sandbox HTTP contract."""
from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

import httpx

from ndr_rescue.domain.conversation import DeliverySlot
from ndr_rescue.identity import customer_identity_hash
from ndr_rescue.tms.mock import MockNdr
from ndr_rescue.tms.rate_limit import InMemorySlidingWindowLimiter
from ndr_rescue.tms.transport import TmsHttpError, TmsTransport, TmsTransportError, TmsUncertainWriteError


class LiveTmsAdapter:
    """Verified live API client with an isolated client and limiter for each key."""

    def __init__(self, base_url: str, identity_hmac_secret: str) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("Live TMS requires an HTTPS base URL")
        if not identity_hmac_secret:
            raise ValueError("CUSTOMER_IDENTITY_HMAC_KEY is required in live mode")
        self.base_url = base_url.rstrip("/")
        self.identity_hmac_secret = identity_hmac_secret
        self._transports: dict[str, TmsTransport] = {}
        self._clients: dict[str, httpx.AsyncClient] = {}

    @staticmethod
    def tenant_for_api_key(api_key: str) -> str:
        if not api_key:
            raise ValueError("TMS API key is required")
        return "tms-" + hashlib.sha256(api_key.encode()).hexdigest()[:24]

    def _transport(self, api_key: str) -> TmsTransport:
        if not api_key:
            raise ValueError("TMS API key is required")
        fingerprint = hashlib.sha256(api_key.encode()).hexdigest()
        transport = self._transports.get(fingerprint)
        if transport is None:
            client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(8.0),
                headers={"Authorization": f"Bearer {api_key}"},
            )
            self._clients[fingerprint] = client
            transport = TmsTransport(
                client,
                InMemorySlidingWindowLimiter(limit=30, window_seconds=60),
                fingerprint,
            )
            self._transports[fingerprint] = transport
        return transport

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()
        self._transports.clear()

    async def _json(
        self,
        api_key: str,
        method: str,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
        payload: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        priority: str = "conversation",
    ) -> Any:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        response = await self._transport(api_key).request(
            method,
            path,
            headers=headers,
            params=params,
            json=payload,
            priority=priority,
        )
        try:
            return response.json()
        except ValueError as exc:
            raise TmsTransportError("TMS returned a non-JSON response") from exc

    @staticmethod
    def _record(value: Any, tenant_id: str, secret: str) -> MockNdr:
        if not isinstance(value, dict):
            raise TmsTransportError("TMS NDR item has an unexpected shape")
        try:
            customer = value["customer"]
            address = value["address"]
            phone = str(customer["phone"])
            return MockNdr(
                ndr_id=str(value["ndr_id"]),
                awb=str(value["awb"]),
                brand=str(value["brand"]),
                reason_code=str(value["reason_code"]),
                city=str(address["city"]),
                attempted_at=str(value["attempted_at"]),
                preferred_language=(
                    str(customer["preferred_language"])
                    if customer.get("preferred_language")
                    else None
                ),
                customer_identity_hash=customer_identity_hash(tenant_id, phone, secret),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise TmsTransportError("TMS NDR item is missing a required field") from exc

    async def list_ndrs(self, api_key: str, page: int) -> list[MockNdr]:
        body = await self._json(
            api_key,
            "GET",
            "/v1/ndr",
            params={"status": "open", "page": page, "per_page": 50},
            priority="poll",
        )
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise TmsTransportError("TMS NDR page has an unexpected shape")
        tenant = self.tenant_for_api_key(api_key)
        return [self._record(item, tenant, self.identity_hmac_secret) for item in body["data"]]

    async def get_ndr_by_awb(self, api_key: str, awb: str) -> MockNdr | None:
        body = await self._json(api_key, "GET", "/v1/ndr", params={"awb": awb})
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise TmsTransportError("TMS NDR lookup has an unexpected shape")
        records = [item for item in body["data"] if isinstance(item, dict) and item.get("awb") == awb]
        if not records:
            return None
        if len(records) != 1:
            raise TmsTransportError("TMS returned duplicate NDRs for one AWB")
        return self._record(records[0], self.tenant_for_api_key(api_key), self.identity_hmac_secret)

    async def shipment(self, api_key: str, awb: str) -> dict[str, Any] | None:
        try:
            body = await self._json(api_key, "GET", f"/v1/shipments/{awb}")
        except TmsHttpError as exc:
            if exc.status_code == 404:
                return None
            raise
        if not isinstance(body, dict) or body.get("awb") != awb or not isinstance(body.get("timeline"), list):
            raise TmsTransportError("TMS shipment response has an unexpected shape")
        return body

    async def is_pincode_serviceable(self, api_key: str, pincode: str) -> bool | None:
        body = await self._json(api_key, "GET", f"/v1/pincodes/{pincode}")
        if not isinstance(body, dict) or body.get("pincode") != pincode:
            raise TmsTransportError("TMS pincode response has an unexpected shape")
        if not isinstance(body.get("valid"), bool) or not isinstance(body.get("serviceable"), bool):
            raise TmsTransportError("TMS pincode response is missing serviceability")
        return body["valid"] and body["serviceable"]

    @staticmethod
    def _verified(action: str, shipment: dict[str, Any], details: dict[str, Any]) -> bool:
        if action == "reattempt":
            attempt = shipment.get("next_attempt")
            return bool(
                isinstance(attempt, dict)
                and attempt.get("date") == details.get("date")
                and attempt.get("slot") == details.get("slot")
            )
        if action == "address_update":
            address = shipment.get("address") or {}
            return all(address.get(key) == details.get(key) for key in ("line1", "landmark", "city", "pincode"))
        if action == "prepaid":
            return shipment.get("payment_mode") == "PREPAID_PENDING" and isinstance(shipment.get("payment_link"), str)
        if action == "rto":
            return shipment.get("status") == "RTO_CONFIRMED"
        if action == "opt_out":
            return shipment.get("opted_out") is True
        return False

    async def _write_and_verify(
        self,
        api_key: str,
        awb: str,
        action: str,
        path: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        response: dict[str, Any] | None = None
        try:
            result = await self._json(
                api_key,
                "POST",
                path,
                payload=payload,
                idempotency_key=idempotency_key,
            )
            response = result if isinstance(result, dict) else None
        except TmsUncertainWriteError:
            # A write may have applied after the response was lost. Reuse its key
            # on transport retries, then inspect the actual shipment state.
            response = None
        shipment = await self.shipment(api_key, awb)
        if shipment is None or not self._verified(action, shipment, payload):
            return {"verified": False}
        verified: dict[str, Any] = {"verified": True}
        if action == "prepaid":
            payment_link = (response or {}).get("payment_link") or shipment.get("payment_link")
            if not isinstance(payment_link, str) or not payment_link.startswith("https://"):
                return {"verified": False}
            verified["payment_link"] = payment_link
        return verified

    async def create_reattempt(
        self, api_key: str, awb: str, attempt_date: date, slot: DeliverySlot, idempotency_key: str
    ) -> dict:
        payload = {"date": attempt_date.isoformat(), "slot": slot.value, "note": "Customer confirmed re-attempt"}
        return await self._write_and_verify(api_key, awb, "reattempt", f"/v1/shipments/{awb}/reattempt", payload, idempotency_key)

    async def update_address(
        self, api_key: str, awb: str, details: dict[str, str], idempotency_key: str
    ) -> dict:
        payload = {key: details[key] for key in ("line1", "landmark", "city", "pincode")}
        return await self._write_and_verify(api_key, awb, "address_update", f"/v1/shipments/{awb}/address", payload, idempotency_key)

    async def start_prepaid(self, api_key: str, awb: str, idempotency_key: str) -> dict:
        return await self._write_and_verify(api_key, awb, "prepaid", f"/v1/shipments/{awb}/payment-mode", {"mode": "prepaid"}, idempotency_key)

    async def confirm_rto(self, api_key: str, awb: str, idempotency_key: str) -> dict:
        return await self._write_and_verify(api_key, awb, "rto", f"/v1/shipments/{awb}/rto", {"reason": "customer_requested"}, idempotency_key)

    async def opt_out(self, api_key: str, awb: str, idempotency_key: str) -> dict:
        return await self._write_and_verify(api_key, awb, "opt_out", f"/v1/shipments/{awb}/opt-out", {}, idempotency_key)

    async def reconcile(
        self,
        api_key: str,
        idempotency_key: str,
        *,
        awb: str | None = None,
        action: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict | None:
        del idempotency_key
        if not awb or not action:
            return None
        shipment = await self.shipment(api_key, awb)
        values = details or {}
        normalized = {
            "date": values.get("date", values.get("scheduled_date")),
            "slot": values.get("slot"),
            "line1": values.get("line1", values.get("address_line")),
            "landmark": values.get("landmark"),
            "city": values.get("city"),
            "pincode": values.get("pincode"),
            "mode": values.get("mode", "prepaid"),
        }
        return {"verified": True} if shipment and self._verified(action, shipment, normalized) else None
