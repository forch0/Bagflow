"""Consumer process: subscribes to raw.events.v1 and normalises each event.

Failure handling (doc 04 §8): a poison event goes to the DLQ and its raw
row is flagged; unrelated events keep flowing.
"""

import asyncio
import logging
import uuid

import sqlalchemy as sa

from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.journey.normaliser import process_raw_event
from bagflow.shared.broker import TOPIC_DLQ, TOPIC_RAW, BrokerMessage, EventBroker
from bagflow.shared.clock import utcnow
from bagflow.shared.db import session_scope

log = logging.getLogger(__name__)
GROUP = "normaliser"


async def handle_message(broker: EventBroker, msg: BrokerMessage) -> None:
    raw_event_id = msg.payload.get("raw_event_id")
    if not raw_event_id:
        return
    try:
        async with session_scope() as session:
            await process_raw_event(session, broker, raw_event_id)
            await session.commit()
    except Exception:
        log.exception("normalisation failed", extra={"event_id": raw_event_id})
        await broker.publish(
            TOPIC_DLQ,
            key=msg.key,
            payload={"raw_event_id": raw_event_id, "error": "normalisation_failed"},
            headers=msg.headers,
        )
        try:
            async with session_scope() as session:
                raw = (
                    await session.execute(
                        sa.select(RawEvent).where(RawEvent.id == uuid.UUID(raw_event_id))
                    )
                ).scalar_one_or_none()
                if raw is not None:
                    raw.processed_at = utcnow()
                    raw.quarantine_detail = "consumer_error"
                    await session.commit()
        except Exception:
            log.exception("failed to flag errored raw event")


async def run(broker: EventBroker) -> None:
    await broker.subscribe(TOPIC_RAW, GROUP, lambda m: handle_message(broker, m))


async def main() -> None:
    from bagflow.shared.broker import init_broker
    from bagflow.shared.config import get_settings
    from bagflow.shared.db import init_engine
    from bagflow.shared.logging import configure_logging
    from bagflow.shared.payload_store import init_payload_store

    settings = get_settings()
    configure_logging(settings.log_level, service="consumer")
    init_engine(settings.database_url)
    init_payload_store(
        settings.payload_store, payload_dir=settings.payload_dir,
        s3_endpoint=settings.s3_endpoint, s3_bucket=settings.s3_bucket,
        s3_access_key=settings.s3_access_key, s3_secret_key=settings.s3_secret_key,
    )
    broker = init_broker(settings.broker_backend, settings.broker_bootstrap)
    log.info("consumer started")
    await run(broker)


if __name__ == "__main__":
    asyncio.run(main())
