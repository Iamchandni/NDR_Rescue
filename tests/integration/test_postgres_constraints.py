import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ndr_rescue import models  # noqa: F401
from ndr_rescue.db import Base
from ndr_rescue.models import NdrEvent


@pytest.fixture
def postgres_session():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    session = Session(engine)
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        engine.dispose()


def test_ndr_event_deduplication_is_enforced_by_postgres(postgres_session: Session) -> None:
    tenant = f"test-{uuid.uuid4()}"
    event = NdrEvent(
        tenant_id=tenant,
        source_event_id="NDR-DUPLICATE-CHECK",
        awb="AWB-TEST",
        brand="Test",
        reason_code="CUSTOMER_NOT_REACHABLE",
        occurred_at=datetime.now(timezone.utc),
        source_metadata={},
    )
    postgres_session.add(event)
    postgres_session.flush()
    postgres_session.add(
        NdrEvent(
            tenant_id=tenant,
            source_event_id="NDR-DUPLICATE-CHECK",
            awb="AWB-TEST-2",
            brand="Test",
            reason_code="CUSTOMER_NOT_REACHABLE",
            occurred_at=event.occurred_at,
            source_metadata={},
        )
    )
    with pytest.raises(IntegrityError):
        postgres_session.flush()

