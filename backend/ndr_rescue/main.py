import logging
import asyncio
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from ndr_rescue.config import get_settings
from ndr_rescue.db import get_engine
from ndr_rescue.db import new_session
from ndr_rescue.db import Base
from ndr_rescue import models  # noqa: F401
from ndr_rescue.api.ops import router as operations_router
from ndr_rescue.api.evaluation import router as evaluation_router

logging.basicConfig(
    level=get_settings().log_level,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("ndr_rescue")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("application_start", extra={"environment": get_settings().app_env})
    if get_settings().database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=get_engine())
        with get_engine().begin() as connection:
            connection.exec_driver_sql(
                "CREATE TRIGGER IF NOT EXISTS shipment_timeline_no_update "
                "BEFORE UPDATE ON shipment_timeline_events BEGIN "
                "SELECT RAISE(ABORT, 'shipment_timeline_events is append-only'); END"
            )
            connection.exec_driver_sql(
                "CREATE TRIGGER IF NOT EXISTS shipment_timeline_no_delete "
                "BEFORE DELETE ON shipment_timeline_events BEGIN "
                "SELECT RAISE(ABORT, 'shipment_timeline_events is append-only'); END"
            )
    settings = get_settings()
    if settings.tms_mode == "live" and settings.tms_api_key.get_secret_value():
        from ndr_rescue.tms.credentials import store_tms_credential
        from ndr_rescue.tms.factory import get_tms_adapter

        adapter = get_tms_adapter()
        tenant_id = adapter.tenant_for_api_key(settings.tms_api_key.get_secret_value())
        with new_session() as session:
            with session.begin():
                store_tms_credential(
                    session,
                    tenant_id,
                    settings.tms_api_key.get_secret_value(),
                    "live",
                )
    from ndr_rescue.worker import run_forever

    worker_stop = threading.Event()
    worker_task = asyncio.create_task(run_forever(worker_stop))
    yield
    worker_stop.set()
    worker_task.cancel()
    await asyncio.gather(worker_task, return_exceptions=True)
    from ndr_rescue.tms.factory import get_tms_adapter

    if get_tms_adapter.cache_info().currsize:
        adapter = get_tms_adapter()
        if hasattr(adapter, "aclose"):
            await adapter.aclose()
    if get_engine.cache_info().currsize:
        get_engine().dispose()


app = FastAPI(
    title="Dellivery NDR Rescue API",
    version="0.1.0",
    description="Dellivery NDR rescue pilot with live TMS sandbox integration and protected operations APIs.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
app.include_router(operations_router)
if get_settings().evaluation_mode:
    app.include_router(evaluation_router)

@app.get("/health/live", tags=["health"])
def live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/health/ready", tags=["health"])
def ready() -> dict[str, str]:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


static_dir = Path(__file__).resolve().parents[2] / "web" / "dist"
if static_dir.is_dir():
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")
