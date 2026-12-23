"""Load benchmark (18 §Phase-5 item 2): larger synthetic dataset through
the real pipeline, in-process.

Runs seed → generate N bags → ingest_batch in 500-item chunks → drain
the consumer → record throughput + outcome counts. Numbers land in
docs/benchmarks/latest.json and stdout.

    python -m bagflow.simulation.benchmark --bags 1840
"""

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa

from bagflow.apps.consumer.main import handle_message
from bagflow.modules.cases.models import RecoveryCase, RecoveryTask
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.ingestion.service import ingest_batch
from bagflow.modules.integrations.models import SourceSystem
from bagflow.modules.journey.models import BagJourney, CanonicalEvent
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.shared.broker import get_broker
from bagflow.shared.db import session_scope
from bagflow.shared.payload_store import get_payload_store
from bagflow.simulation.generator import ScenarioPlan
from bagflow.simulation.seed import seed

CHUNK = 500


async def _drain(broker) -> int:
    n = 0
    for msg in list(broker._topics.get("raw.events.v1", [])):
        await handle_message(broker, msg)
        n += 1
    return n


async def run(bags: int) -> dict:
    plan = ScenarioPlan(total_bags=bags)
    broker = get_broker()
    per_source = plan.initial_events()
    offered = sum(len(v) for v in per_source.values())

    async with session_scope() as s:
        sources = {
            src.name: src
            for src in (await s.execute(sa.select(SourceSystem))).scalars().all()
        }

    t0 = time.perf_counter()
    ingested = quarantined = duplicates = 0
    for name, events in per_source.items():
        src = sources[name]
        for i in range(0, len(events), CHUNK):
            async with session_scope() as s:
                results = await ingest_batch(
                    s, get_payload_store(), broker,
                    source=src, items=events[i:i + CHUNK],
                    skew_seconds=86400,
                )
            ingested += sum(1 for r in results if r.status == "ACCEPTED")
            quarantined += sum(1 for r in results if r.status == "QUARANTINED")
            duplicates += sum(1 for r in results if r.status == "DUPLICATE")
    ingest_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    processed = await _drain(broker)
    process_s = time.perf_counter() - t1

    async with session_scope() as s:
        counts = {
            "raw_events": (await s.execute(
                sa.select(sa.func.count()).select_from(RawEvent)
            )).scalar_one(),
            "canonical_events": (await s.execute(
                sa.select(sa.func.count()).select_from(CanonicalEvent)
            )).scalar_one(),
            "journeys": (await s.execute(
                sa.select(sa.func.count()).select_from(BagJourney)
            )).scalar_one(),
            "assessments": (await s.execute(
                sa.select(sa.func.count()).select_from(ConnectionAssessment)
            )).scalar_one(),
            "cases": (await s.execute(
                sa.select(sa.func.count()).select_from(RecoveryCase)
            )).scalar_one(),
            "tasks": (await s.execute(
                sa.select(sa.func.count()).select_from(RecoveryTask)
            )).scalar_one(),
        }

    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "bags": bags,
        "events_offered": offered,
        "accepted": ingested,
        "quarantined": quarantined,
        "duplicates": duplicates,
        "consumer_msgs": processed,
        "ingest_seconds": round(ingest_s, 2),
        "ingest_events_per_s": round(ingested / ingest_s, 1) if ingest_s else 0,
        "process_seconds": round(process_s, 2),
        "process_events_per_s": (
            round(processed / process_s, 1) if process_s else 0
        ),
        "counts": counts,
    }


async def amain() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bags", type=int, default=1840)
    ap.add_argument("--db", default="sqlite+aiosqlite:///./var/bench.db")
    ap.add_argument("--out", default="docs/benchmarks/latest.json")
    args = ap.parse_args()

    import os

    os.environ.setdefault("DATABASE_URL", args.db)
    os.environ.setdefault("PAYLOAD_DIR", "var/bench-payloads")
    from bagflow.shared.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    db_path = Path(args.db.split("///")[-1])
    if db_path.exists():
        db_path.unlink()

    from bagflow.shared.broker import init_broker
    from bagflow.shared.db import init_engine
    from bagflow.shared.payload_store import init_payload_store

    init_engine(settings.database_url)
    init_payload_store("filesystem", payload_dir=settings.payload_dir)
    init_broker("memory")
    ids = await seed(settings.database_url)
    print(f"seeded ({len(ids)} ids); running {args.bags} bags...")

    result = await run(args.bags)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(amain())
