"""Event ingestion endpoints."""

import json
from datetime import datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from zapier_triggers_api.auth import get_current_org
from zapier_triggers_api.config import settings
from zapier_triggers_api.database import get_session
from zapier_triggers_api.models import DeliveryStatus, Event, EventDelivery, Organization
from zapier_triggers_api.rate_limit import check_rate_limit
from zapier_triggers_api.redis_client import get_redis
from zapier_triggers_api.schemas import EventCreate, EventResponse

router = APIRouter(prefix="/api/events", tags=["events"])


async def check_deduplication(
    dedup_id: str,
    org_id: str,
    redis: Redis,
) -> None:
    """Check if event with dedup_id already exists."""
    key = f"dedup:{org_id}:{dedup_id}"
    exists = await redis.get(key)

    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate event detected",
        )

    # Set dedup key with 24h expiry
    await redis.setex(key, 86400, "1")


async def queue_event(event_id: str, org_id: str, redis: Redis) -> None:
    """Queue event to Redis Streams for delivery."""
    stream_data: dict[str, str | int | float] = {
        "event_id": str(event_id),
        "org_id": str(org_id),
        "timestamp": datetime.utcnow().isoformat(),
    }
    await redis.xadd(settings.redis_stream_name, stream_data)  # type: ignore[arg-type]


@router.post(
    "",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_event(
    event_data: EventCreate,
    org: Annotated[Organization, Depends(get_current_org)],
    session: Annotated[AsyncSession, Depends(get_session)],
    redis: Annotated[Redis, Depends(get_redis)],
) -> EventResponse:
    """Ingest a new event."""
    # Check rate limit
    await check_rate_limit(org, redis)

    # Check deduplication
    if event_data.dedup_id:
        await check_deduplication(event_data.dedup_id, str(org.id), redis)

    # Validate payload size
    payload_size = len(json.dumps(event_data.data))
    if payload_size > 256 * 1024:  # 256KB
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Payload exceeds 256KB limit",
        )

    # Capture org_id before commit (will be expired after)
    org_id = org.id

    # Create event and delivery record in transaction
    event_id = uuid4()
    event_type = event_data.type
    event_created_at = datetime.utcnow()

    event = Event(
        id=event_id,
        org_id=org_id,
        type=event_type,
        dedup_id=event_data.dedup_id,
        payload=event_data.data,
        created_at=event_created_at,
    )

    delivery = EventDelivery(
        id=uuid4(),
        event_id=event_id,
        status=DeliveryStatus.PENDING,
        attempts=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    session.add(event)
    session.add(delivery)
    await session.commit()
    # Removed session.refresh(event) - not needed, all data already captured

    # Queue for delivery
    await queue_event(str(event_id), str(org_id), redis)

    return EventResponse(
        id=event_id,
        type=event_type,
        created_at=event_created_at.isoformat(),
        status="pending",
    )
