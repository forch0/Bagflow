"""Realtime SSE stream (doc 09 §9): an in-process fan-out hub fed by the
outbox topic — the same events the relay publishes (case opens,
verifications, escalations) reach the UI without polling."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from bagflow.modules.identity.auth import Principal, require

log = logging.getLogger(__name__)

HEARTBEAT_S = 15
QUEUE_MAX = 200


class SSEHub:
    """Fan-out of outbox messages to connected SSE clients."""

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_MAX)
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)

    def publish(self, payload: dict) -> None:
        for q in list(self._queues):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                # slow consumer: drop oldest, keep the stream live
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except asyncio.QueueEmpty:
                    pass


_hub = SSEHub()


def get_hub() -> SSEHub:
    return _hub


async def wire_broker(broker) -> asyncio.Task:
    """Subscribe the hub to the outbox topic (group 'sse' gets every
    event — Kafka consumer-group semantics)."""
    from bagflow.shared.broker import TOPIC_OUTBOX

    async def _on_msg(msg) -> None:
        _hub.publish({
            "type": msg.payload.get("event_type"),
            "aggregate_type": msg.payload.get("aggregate_type"),
            "aggregate_id": msg.payload.get("aggregate_id"),
            "payload": msg.payload.get("payload"),
        })

    return asyncio.create_task(broker.subscribe(TOPIC_OUTBOX, "sse", _on_msg))


router = APIRouter(prefix="/api/v1", tags=["events"])

OpsView = Depends(require("cases:view"))


@router.get("/events/stream")
async def event_stream(principal: Principal = OpsView) -> StreamingResponse:
    """Authenticated stream (09 §9). Scope filtering happens on payload
    station_id when present — org-wide broadcasts reach all callers."""
    hub = get_hub()
    queue = hub.subscribe()

    scopes = principal.scoped_station_ids()
    unscoped = None in scopes

    def _visible(payload: dict) -> bool:
        if unscoped:
            return True
        sid = (payload.get("payload") or {}).get("station_id")
        return sid is None or str(sid) in {str(s) for s in scopes if s}

    async def _gen() -> AsyncIterator[str]:
        try:
            while True:
                try:
                    payload = await asyncio.wait_for(
                        queue.get(), timeout=HEARTBEAT_S
                    )
                    if _visible(payload):
                        yield f"data: {json.dumps(payload, default=str)}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            hub.unsubscribe(queue)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
