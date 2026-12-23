"""Scenario runner: pushes a ScenarioPlan through the ingestion HTTP API.

Usage (after `make seed` and API running):
    python -m bagflow.simulation.runner --api http://localhost:8000 \
        --token-file var/source-tokens.json
"""

import argparse
import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx

from bagflow.simulation.generator import ScenarioPlan

log = logging.getLogger(__name__)


async def run_scenario(api_base: str, tokens: dict[str, str], plan: ScenarioPlan) -> dict:
    """Emit all initial events, then the T-40 flight update."""
    counts: dict[str, dict[str, int]] = {}
    async with httpx.AsyncClient(base_url=api_base, timeout=300) as client:
        for source, events in plan.initial_events().items():
            token = tokens.get(source)
            if not token:
                raise SystemExit(f"no token for source {source}; run seed first")
            totals = {"sent": 0, "accepted": 0, "rejected": 0, "duplicates": 0}
            for i in range(0, len(events), 400):  # stay under batch_max
                resp = await _post_events(
                    client, token, {"events": events[i : i + 400]}
                )
                body = resp.json()
                totals["sent"] += len(events[i : i + 400])
                totals["accepted"] += body["accepted"]
                totals["rejected"] += body["rejected"]
                totals["duplicates"] += body["duplicates"]
            counts[source] = totals
            log.info("ingested batch", extra={"source_id": source})

        # flight update a bit later
        for e in plan.flight_update_events(900000):
            resp = await _post_events(
                client, tokens["mock_flight_provider"], e
            )
    return counts


async def _post_events(client, token: str, body):
    """POST with Retry-After handling — the source token bucket (04 §4)
    429s bursts that exceed sustained rate."""
    import asyncio

    for _attempt in range(10):
        resp = await client.post(
            "/api/v1/integrations/events",
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code != 429:
            resp.raise_for_status()
            return resp
        wait = float(resp.headers.get("Retry-After", "2"))
        log.info("rate limited; backing off", extra={"retry_after": wait})
        await asyncio.sleep(min(wait, 30) + 0.2)
    resp.raise_for_status()
    return resp


async def amain() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--token-file", default="var/source-tokens.json")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--bags", type=int, default=184)
    args = p.parse_args()

    tokens = json.loads(Path(args.token_file).read_text())
    plan = ScenarioPlan(seed=args.seed, total_bags=args.bags,
                        now=datetime.now(UTC))
    counts = await run_scenario(args.api, tokens, plan)
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(amain())
