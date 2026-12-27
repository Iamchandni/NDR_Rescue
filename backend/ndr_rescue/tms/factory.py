from functools import lru_cache
from pathlib import Path

from ndr_rescue.config import get_settings
from ndr_rescue.tms.mock import MockTmsAdapter


@lru_cache
def get_tms_adapter() -> MockTmsAdapter:
    settings = get_settings()
    if settings.tms_mode != "mock":
        raise RuntimeError("Live TMS adapter is unavailable until Dellivery API contracts are verified")
    if not settings.tms_seed_file:
        raise RuntimeError("TMS_SEED_FILE must point to the local pilot NDR JSONL file in mock mode")
    pins = {
        value.strip()
        for value in settings.mock_serviceable_pincodes.split(",")
        if value.strip()
    }
    return MockTmsAdapter.from_jsonl(
        Path(settings.tms_seed_file),
        pins,
        settings.customer_identity_hmac_key.get_secret_value(),
    )


def reset_tms_adapter_cache() -> None:
    get_tms_adapter.cache_clear()
