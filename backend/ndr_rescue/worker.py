import asyncio
import logging
import signal
import threading
from uuid import uuid4

from sqlalchemy import select

from ndr_rescue.config import get_settings
from ndr_rescue.db import new_session
from ndr_rescue.messaging.ports import MockMessageChannel
from ndr_rescue.models import Conversation, ConversationStatus, TmsCredential
from ndr_rescue.security import MessageCipher
from ndr_rescue.services.ingestion import ingest_all_pages
from ndr_rescue.services.outbox import claim_next_outbound, mark_message_sent
from ndr_rescue.services.scheduler import (
    DESK_ESCALATION_KIND,
    claim_due_job,
    escalate_claimed_job,
    queue_claimed_reminder,
)
from ndr_rescue.services.timeline import append_timeline_event
from ndr_rescue.tms.credentials import load_api_key
from ndr_rescue.tms.factory import get_tms_adapter

logger = logging.getLogger("ndr_rescue.worker")
stop_event = threading.Event()
worker_id = f"worker-{uuid4()}"
channel = MockMessageChannel()


def stop_worker(*_: object) -> None:
    stop_event.set()


async def _poll_ndrs() -> None:
    settings = get_settings()
    if settings.tms_mode != "mock":
        logger.warning("worker_poll_disabled_without_verified_live_adapter")
        return
    try:
        adapter = get_tms_adapter()
    except (RuntimeError, OSError, ValueError) as exc:
        logger.warning("worker_poll_unavailable", extra={"error_type": type(exc).__name__})
        return
    with new_session() as session:
        tenant_ids = list(
            session.scalars(
                select(TmsCredential.tenant_id).where(TmsCredential.mode == "mock")
            ).all()
        )
    for tenant_id in tenant_ids:
        with new_session() as session:
            try:
                api_key = load_api_key(session, tenant_id)
                session.commit()
                with session.begin():
                    inserted = await ingest_all_pages(
                        session,
                        adapter=adapter,
                        api_key=api_key,
                        tenant_id=tenant_id,
                    )
                if inserted:
                    logger.info("ndr_poll_completed", extra={"tenant": tenant_id, "new_events": inserted})
            except Exception as exc:
                session.rollback()
                logger.error(
                    "ndr_poll_failed",
                    extra={"tenant": tenant_id, "error_type": type(exc).__name__},
                )


async def _queue_one_reminder() -> None:
    with new_session() as session:
        try:
            with session.begin():
                job = claim_due_job(session, worker_id)
                if job is not None:
                    if job.kind == DESK_ESCALATION_KIND:
                        escalated = escalate_claimed_job(session, job.id)
                        if escalated:
                            logger.info("no_reply_escalated_to_desk")
                    else:
                        queued = queue_claimed_reminder(session, job.id)
                        if queued:
                            logger.info("single_reminder_queued")
        except Exception as exc:
            session.rollback()
            logger.error("reminder_job_failed", extra={"error_type": type(exc).__name__})


async def _dispatch_one_message() -> bool:
    with new_session() as session:
        try:
            with session.begin():
                message = claim_next_outbound(session, worker_id)
                if message is None:
                    return False
                conversation = session.get(Conversation, message.conversation_id)
                if conversation is None or message.body_ciphertext is None:
                    message.status = "failed"
                    return False
                encrypted_key = get_settings().message_encryption_key.get_secret_value()
                cipher = MessageCipher(encrypted_key)
                body = cipher.decrypt(
                    message.body_ciphertext,
                    associated_data=f"{conversation.tenant_id}:{conversation.id}:{message.id}".encode(),
                )
                external_id = await channel.send(
                    tenant_id=conversation.tenant_id,
                    customer_identity_hash=conversation.customer_identity_hash,
                    text=body,
                    idempotency_key=message.idempotency_key or str(message.id),
                )
                message_id = message.id
                awb = conversation.awb
                tenant_id = conversation.tenant_id
                mark_message_sent(session, message_id, external_id)
                if message.idempotency_key and message.idempotency_key.startswith("initial:"):
                    if conversation.status == ConversationStatus.OUTREACH_PENDING:
                        conversation.status = ConversationStatus.ACTIVE
                append_timeline_event(
                    session,
                    tenant_id=tenant_id,
                    awb=awb,
                    event_type="outbound_message_dispatched",
                    actor=message.sender,
                    payload={"message_id": str(message_id), "channel": "mock"},
                )
                return True
        except Exception as exc:
            session.rollback()
            logger.error("outbound_dispatch_failed", extra={"error_type": type(exc).__name__})
            return False
    return False


async def run_once() -> None:
    await _poll_ndrs()
    await _queue_one_reminder()
    for _ in range(100):
        if not await _dispatch_one_message():
            break


async def run_forever(stop: threading.Event | None = None) -> None:
    stop = stop or stop_event
    logging.basicConfig(
        level=get_settings().log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger.info("worker_started", extra={"mode": get_settings().tms_mode})
    while not stop.is_set():
        await run_once()
        for _ in range(get_settings().poll_interval_seconds):
            if stop.is_set():
                break
            await asyncio.sleep(1)
    logger.info("worker_stopped")


def main() -> None:
    signal.signal(signal.SIGTERM, stop_worker)
    signal.signal(signal.SIGINT, stop_worker)
    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
