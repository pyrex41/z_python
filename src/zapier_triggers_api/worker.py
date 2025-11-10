"""Background worker for event delivery."""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from redis.asyncio import Redis
from sqlalchemy import update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from zapier_triggers_api.config import settings
from zapier_triggers_api.database import get_session
from zapier_triggers_api.models import DeliveryStatus, Event, EventDelivery, Organization

logger = logging.getLogger(__name__)

MAX_RETRIES = 5
RETRY_DELAYS = [30, 60, 300, 900, 3600]  # 30s, 1m, 5m, 15m, 1h


async def calculate_next_retry(attempts: int) -> datetime | None:
    """Calculate next retry time with exponential backoff."""
    if attempts >= MAX_RETRIES:
        return None
    delay = RETRY_DELAYS[attempts] if attempts < len(RETRY_DELAYS) else RETRY_DELAYS[-1]
    return datetime.utcnow() + timedelta(seconds=delay)


async def deliver_event(
    event: Event,
    delivery: EventDelivery,
    org: Organization,
    session: AsyncSession,
) -> bool:
    """Deliver event to webhook URL."""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                org.webhook_url,
                json={
                    "event_id": str(event.id),
                    "event_type": event.type,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat(),
                },
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()

        # Success
        update_stmt = (
            update(EventDelivery)
            .where(EventDelivery.id == delivery.id)  # type: ignore[arg-type]
            .values(
                status=DeliveryStatus.DELIVERED,
                delivered_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )
        await session.exec(update_stmt)
        await session.commit()
        logger.info(f"Delivered event {event.id} to {org.name}")
        return True

    except Exception as e:
        # Failed - update retry logic
        attempts = delivery.attempts + 1
        next_retry = await calculate_next_retry(attempts)

        if next_retry:
            status = DeliveryStatus.RETRYING
            logger.warning(f"Delivery failed for event {event.id}, retry #{attempts}: {e}")
        else:
            status = DeliveryStatus.FAILED
            logger.error(f"Delivery permanently failed for event {event.id}: {e}")

        update_stmt = (
            update(EventDelivery)
            .where(EventDelivery.id == delivery.id)  # type: ignore[arg-type]
            .values(
                status=status,
                attempts=attempts,
                error_message=str(e)[:2048],
                last_attempt_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )
        await session.exec(update_stmt)
        await session.commit()
        return False


async def process_event(event_id: UUID, org_id: UUID, session: AsyncSession) -> None:
    """Process a single event from the queue."""
    # Fetch event, delivery, and org
    event_query = select(Event).where(Event.id == event_id)
    event = (await session.exec(event_query)).first()

    if not event:
        logger.error(f"Event {event_id} not found")
        return

    delivery_query = select(EventDelivery).where(EventDelivery.event_id == event_id)
    delivery = (await session.exec(delivery_query)).first()

    if not delivery:
        logger.error(f"Delivery record for event {event_id} not found")
        return

    org_query = select(Organization).where(Organization.id == org_id)
    org = (await session.exec(org_query)).first()

    if not org:
        logger.error(f"Organization {org_id} not found")
        return

    # Check if delivery already completed or max retries reached
    if delivery.status == DeliveryStatus.DELIVERED:
        logger.info(f"Event {event_id} already delivered")
        return

    if delivery.attempts >= MAX_RETRIES:
        logger.info(f"Event {event_id} reached max retries")
        return

    await deliver_event(event, delivery, org, session)


async def consume_stream(redis: Redis, session_factory: Callable[[], Any]) -> None:
    """Consume events from Redis Streams."""
    consumer_group = "delivery-workers"
    consumer_name = "worker-1"

    # Create consumer group if not exists
    try:
        await redis.xgroup_create(
            settings.redis_stream_name, consumer_group, id="0", mkstream=True
        )
    except Exception:
        pass  # Group already exists

    logger.info("Worker started, listening for events...")

    while True:
        try:
            # Read from stream
            messages = await redis.xreadgroup(
                groupname=consumer_group,
                consumername=consumer_name,
                streams={settings.redis_stream_name: ">"},
                count=10,
                block=5000,
            )

            for stream_name, stream_messages in messages:
                for message_id, data in stream_messages:
                    try:
                        event_id = UUID(data[b"event_id"].decode())
                        org_id = UUID(data[b"org_id"].decode())

                        async for session in session_factory():
                            await process_event(event_id, org_id, session)
                            break

                        # Acknowledge message
                        await redis.xack(settings.redis_stream_name, consumer_group, message_id)

                    except Exception as e:
                        logger.error(f"Error processing message {message_id}: {e}")

        except Exception as e:
            logger.error(f"Stream consumer error: {e}")
            await asyncio.sleep(5)


async def main() -> None:
    """Main worker entry point."""
    logging.basicConfig(level=logging.INFO)

    from zapier_triggers_api.redis_client import redis

    try:
        await consume_stream(redis, get_session)

    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
