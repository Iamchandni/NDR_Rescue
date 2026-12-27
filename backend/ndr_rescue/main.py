import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from ndr_rescue.config import get_settings
from ndr_rescue.db import get_engine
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
    yield
    if get_engine.cache_info().currsize:
        get_engine().dispose()


app = FastAPI(
    title="Dellivery NDR Rescue API",
    version="0.1.0",
    description="Pilot API foundation. TMS writes remain disabled pending contract verification.",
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
