from functools import lru_cache
from pathlib import Path

from ndr_rescue.config import get_settings
from ndr_rescue.tms.live import LiveTmsAdapter
from ndr_rescue.tms.mock import MockTmsAdapter


@lru_cache
def get_tms_adapter() -> MockTmsAdapter | LiveTmsAdapter:
    settings = get_settings()
    if settings.tms_mode == "live":
        if not settings.tms_api_key.get_secret_value():
            raise RuntimeError("DELLIVERY_TMS_KEY is required in live mode")
        return LiveTmsAdapter(
            settings.tms_base_url,
            settings.customer_identity_hmac_key.get_secret_value(),
        )
    if settings.tms_mode == "mock":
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
    raise RuntimeError("TMS_MODE must be live or mock")


def reset_tms_adapter_cache() -> None:
    get_tms_adapter.cache_clear()
