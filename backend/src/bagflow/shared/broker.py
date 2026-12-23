"""Event broker abstraction (spec 01 §4): memory backend for dev/test,
Kafka-compatible backend (Redpanda) for real deployments."""

import asyncio
import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

TOPIC_RAW = "raw.events.v1"
TOPIC_CANONICAL = "canonical.events.v1"
TOPIC_DLQ = "dlq.events.v1"
TOPIC_OUTBOX = "outbox.internal.v1"


@dataclass
class BrokerMessage:
    topic: str
    key: str
    payload: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


Handler = Callable[[BrokerMessage], Awaitable[None]]


class EventBroker(Protocol):
    async def publish(self, topic: str, key: str, payload: dict[str, Any],
                      headers: dict[str, str] | None = None) -> None: ...

    async def subscribe(self, topic: str, group: str, handler: Handler) -> None: ...

    async def close(self) -> None: ...


class InMemoryBroker:
    """In-process pub/sub broker. Delivers to all handlers of a group,
    preserves per-key ordering, and buffers messages published before a
    subscriber attaches (Kafka-like for tests)."""

    def __init__(self) -> None:
        self._topics: dict[str, list[BrokerMessage]] = defaultdict(list)
        self._handlers: dict[tuple[str, str], list[Handler]] = defaultdict(list)
        self._cursors: dict[tuple[str, str, int], int] = {}
        self._cond = asyncio.Condition()
        self._closed = False

    async def publish(self, topic: str, key: str, payload: dict[str, Any],
                      headers: dict[str, str] | None = None) -> None:
        msg = BrokerMessage(topic=topic, key=key, payload=payload, headers=headers or {})
        async with self._cond:
            self._topics[topic].append(msg)
            self._cond.notify_all()

    async def subscribe(self, topic: str, group: str, handler: Handler) -> None:
        idx = len(self._handlers[(topic, group)])
        self._handlers[(topic, group)].append(handler)
        cursor_key = (topic, group, idx)
        self._cursors[cursor_key] = 0
        while not self._closed:
            async with self._cond:
                while self._cursors[cursor_key] >= len(self._topics[topic]) and not self._closed:
                    await self._cond.wait()
                if self._closed:
                    return
                pos = self._cursors[cursor_key]
                batch = self._topics[topic][pos:]
                self._cursors[cursor_key] = len(self._topics[topic])
            for msg in batch:
                await handler(msg)

    async def close(self) -> None:
        async with self._cond:
            self._closed = True
            self._cond.notify_all()


class KafkaBroker:
    """Redpanda/Kafka backend via aiokafka (lazy import so the dependency
    is only required when BROKER_BACKEND=kafka)."""

    def __init__(self, bootstrap: str) -> None:
        self._bootstrap = bootstrap
        self._producer = None
        self._consumers: list[Any] = []

    async def _get_producer(self):
        if self._producer is None:
            from aiokafka import AIOKafkaProducer

            self._producer = AIOKafkaProducer(bootstrap_servers=self._bootstrap)
            await self._producer.start()
        return self._producer

    async def publish(self, topic: str, key: str, payload: dict[str, Any],
                      headers: dict[str, str] | None = None) -> None:
        producer = await self._get_producer()
        kafka_headers = [(k, v.encode()) for k, v in (headers or {}).items()]
        await producer.send_and_wait(
            topic, key=key.encode(), value=json.dumps(payload).encode(), headers=kafka_headers
        )

    async def subscribe(self, topic: str, group: str, handler: Handler) -> None:
        """Blocks in the consume loop — same contract as InMemoryBroker, so
        `await subscribe(...)` stays alive as the caller's run loop."""
        from aiokafka import AIOKafkaConsumer

        consumer = AIOKafkaConsumer(
            topic, bootstrap_servers=self._bootstrap, group_id=group,
            auto_offset_reset="earliest",
        )
        await consumer.start()
        self._consumers.append(consumer)
        try:
            async for record in consumer:
                headers = {k: v.decode() for k, v in (record.headers or [])}
                await handler(BrokerMessage(
                    topic=record.topic,
                    key=record.key.decode() if record.key else "",
                    payload=json.loads(record.value.decode()),
                    headers=headers,
                ))
        finally:
            await consumer.stop()
            self._consumers.remove(consumer)

    async def close(self) -> None:
        for c in self._consumers:
            await c.stop()
        if self._producer is not None:
            await self._producer.stop()


_broker: EventBroker | None = None


def init_broker(backend: str, bootstrap: str = "localhost:9092") -> EventBroker:
    global _broker
    _broker = InMemoryBroker() if backend == "memory" else KafkaBroker(bootstrap)
    return _broker


def get_broker() -> EventBroker:
    assert _broker is not None, "init_broker() has not been called"
    return _broker
