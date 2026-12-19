"""Server-sent events for in-app pushes (package 7: chat).

One Redis pub/sub channel per person: ``events:{company_id}:{employee_id}``. The API
process that handles a write publishes after its commit; whichever API process holds
that person's open stream forwards it. Redis is already in the stack (cache, OTP, token
denylist), so this works across several API workers without new infrastructure.

The company is part of the channel name and comes from the verified JWT on both sides, so
one company's events never reach another company's stream.

A stream closes itself after ``STREAM_SECONDS``; the browser reconnects at once. Short
streams keep a worker from holding a dead connection open and let a revoked session stop
receiving.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterable
from typing import Any

import redis
import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)

STREAM_SECONDS = 55
HEARTBEAT_SECONDS = 15
RETRY_MS = 3000

_client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)


def channel(company_id: uuid.UUID, employee_id: uuid.UUID) -> str:
    return f"events:{company_id}:{employee_id}"


def publish(company_id: uuid.UUID, employee_ids: Iterable[uuid.UUID], event: dict[str, Any]) -> int:
    """Push one event to each person. Never raises: a push that fails must not undo the
    write that caused it (the page still sees it on its next load). Returns the number of
    open streams that received it."""
    data = json.dumps(event, default=str)
    delivered = 0
    for eid in employee_ids:
        try:
            delivered += int(_client.publish(channel(company_id, eid), data))
        except redis.RedisError:
            logger.warning("event_publish_failed", extra={"event_type": event.get("type")})
    return delivered


def _frame(event: dict[str, Any]) -> str:
    return f"event: {event.get('type', 'message')}\ndata: {json.dumps(event, default=str)}\n\n"


async def event_source(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    *,
    seconds: float = STREAM_SECONDS,
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    """The text/event-stream body for one person. Subscribes before the first frame, so
    anything published after the client has read that frame is delivered."""
    import time

    client = aioredis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe(channel(company_id, employee_id))
    try:
        yield f"retry: {RETRY_MS}\n\n"
        ends = time.monotonic() + seconds
        while (left := ends - time.monotonic()) > 0:
            msg = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=min(heartbeat, left)
            )
            if msg is None:
                yield ": ping\n\n"
                continue
            try:
                event = json.loads(msg["data"])
            except (TypeError, ValueError):
                continue
            yield _frame(event)
    finally:
        await pubsub.unsubscribe()
        await pubsub.aclose()
        await client.aclose()
