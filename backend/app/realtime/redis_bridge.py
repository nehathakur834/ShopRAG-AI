"""Optional Redis Pub/Sub bridge for multi-worker websocket fan-out.

The PostgreSQL outbox remains the source of truth; Redis only carries the
already-committed event to workers that hold other websocket connections.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

from app.core.config import settings
from app.realtime.hub import hub
from app.realtime.outbox_worker import WORKER_ID

logger = logging.getLogger(__name__)


async def start_redis_subscriber(stop: asyncio.Event) -> None:
    if not settings.redis_url:
        return
    try:
        from redis import asyncio as aioredis
    except ImportError:  # pragma: no cover
        logger.warning("redis package not installed; realtime fan-out disabled")
        return

    while not stop.is_set():
        client = aioredis.from_url(settings.redis_url)
        try:
            pubsub = client.pubsub()
            await pubsub.psubscribe("shopassist:customer:*")
            logger.info("Redis realtime subscriber connected")
            while not stop.is_set():
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if not message:
                    continue
                try:
                    data = json.loads(message["data"])
                    if data.get("origin") == WORKER_ID:
                        continue
                    customer_id = uuid.UUID(data["customer_id"])
                    await hub.send_to_customer(customer_id, data["event"])
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Bad redis realtime message: %s", exc)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis subscriber error, retrying in 3s: %s", exc)
            await asyncio.sleep(3)
        finally:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                pass
