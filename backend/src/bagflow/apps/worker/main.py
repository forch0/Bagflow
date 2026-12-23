"""Worker process: outbox relay + risk TIME_TICK sweep.

The escalation sweeper arrives with Phase 3; the plumbing (locks,
cadence, outbox publish) is real now.
"""

import asyncio
import logging

import sqlalchemy as sa

from bagflow.modules.system.models import OutboxEvent
from bagflow.shared.broker import TOPIC_OUTBOX, EventBroker
from bagflow.shared.clock import utcnow
from bagflow.shared.db import session_scope

log = logging.getLogger(__name__)

OUTBOX_BATCH = 200
RELAY_INTERVAL_S = 1.0
TICK_INTERVAL_S = 60.0
SWEEP_INTERVAL_S = 30.0


async def relay_outbox_once(broker: EventBroker) -> int:
    async with session_scope() as session:
        pending = (
            await session.execute(
                sa.select(OutboxEvent)
                .where(OutboxEvent.published_at.is_(None))
                .order_by(OutboxEvent.created_at)
                .limit(OUTBOX_BATCH)
            )
        ).scalars().all()
        for ev in pending:
            await broker.publish(
                TOPIC_OUTBOX,
                key=ev.aggregate_id,
                payload={
                    "outbox_id": str(ev.id),
                    "aggregate_type": ev.aggregate_type,
                    "aggregate_id": ev.aggregate_id,
                    "event_type": ev.event_type,
                    "payload": ev.payload,
                },
            )
            ev.published_at = utcnow()
        await session.commit()
        return len(pending)


async def _relay_loop(broker: EventBroker) -> None:
    while True:
        try:
            n = await relay_outbox_once(broker)
            if n:
                log.info("relayed outbox events", extra={"correlation_id": f"count:{n}"})
        except Exception:
            log.exception("outbox relay iteration failed")
        await asyncio.sleep(RELAY_INTERVAL_S)


async def _tick_loop() -> None:
    """Doc 06 §1: periodic TIME_TICK reassessment for journeys near their
    cut-off — time-driven rules move even without new events."""
    from bagflow.modules.risk.service import tick_assessments

    while True:
        try:
            async with session_scope() as session:
                n = await tick_assessments(session)
                if n:
                    log.info("time-tick assessments", extra={"correlation_id": f"count:{n}"})
        except Exception:
            log.exception("risk tick iteration failed")
        await asyncio.sleep(TICK_INTERVAL_S)


async def _sweep_loop() -> None:
    """Doc 08 §4: escalation sweeper — clock-driven case/task transitions."""
    from bagflow.modules.cases.sweeper import sweep_once

    while True:
        try:
            async with session_scope() as session:
                counts = await sweep_once(session)
                if any(counts.values()):
                    log.info(
                        "escalation sweep",
                        extra={"correlation_id": str(counts)},
                    )
        except Exception:
            log.exception("escalation sweep iteration failed")
        await asyncio.sleep(SWEEP_INTERVAL_S)


async def run(broker: EventBroker) -> None:
    log.info("worker started (outbox relay + risk tick + sweeper)")
    await asyncio.gather(_relay_loop(broker), _tick_loop(), _sweep_loop())


async def main() -> None:
    from bagflow.shared.broker import init_broker
    from bagflow.shared.config import get_settings
    from bagflow.shared.db import init_engine
    from bagflow.shared.logging import configure_logging

    settings = get_settings()
    configure_logging(settings.log_level, service="worker")
    init_engine(settings.database_url)
    broker = init_broker(settings.broker_backend, settings.broker_bootstrap)
    await run(broker)


if __name__ == "__main__":
    asyncio.run(main())
