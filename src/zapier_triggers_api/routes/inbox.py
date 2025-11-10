"""Inbox retrieval endpoints."""

import base64
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from zapier_triggers_api.auth import get_current_org
from zapier_triggers_api.database import get_session
from zapier_triggers_api.models import DeliveryStatus, Event, EventDelivery, Organization
from zapier_triggers_api.schemas import AckRequest, AckResponse, InboxEvent, InboxResponse

router = APIRouter(prefix="/inbox", tags=["inbox"])


def encode_cursor(event_id: str, created_at: datetime) -> str:
    """Encode cursor from event ID and timestamp."""
    cursor_str = f"{created_at.isoformat()}:{event_id}"
    return base64.urlsafe_b64encode(cursor_str.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Decode cursor to timestamp and event ID."""
    cursor_str = base64.urlsafe_b64decode(cursor.encode()).decode()
    timestamp_str, event_id = cursor_str.rsplit(":", 1)
    return datetime.fromisoformat(timestamp_str), event_id


@router.get("", response_model=InboxResponse)
async def get_inbox(
    org: Annotated[Organization, Depends(get_current_org)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: int = Query(default=100, ge=1, le=1000),
    cursor: str | None = Query(default=None),
) -> InboxResponse:
    """Get paginated inbox events for organization."""
    from sqlmodel import col

    query = (
        select(Event, EventDelivery)
        .join(EventDelivery, Event.id == EventDelivery.event_id)  # type: ignore[arg-type]
        .where(Event.org_id == org.id)  # type: ignore[arg-type]
        .order_by(col(Event.created_at).desc(), col(Event.id).desc())
    )

    if cursor:
        cursor_time, cursor_id = decode_cursor(cursor)
        query = query.where(
            (col(Event.created_at) < cursor_time)
            | ((col(Event.created_at) == cursor_time) & (col(Event.id) < cursor_id))
        )

    query = query.limit(limit + 1)
    results = await session.exec(query)
    rows = results.all()

    events = []
    for event, delivery in rows[:limit]:
        events.append(
            InboxEvent(
                id=event.id,
                type=event.type,
                payload=event.payload,
                created_at=event.created_at.isoformat(),
                delivery_status=delivery.status.value,
            )
        )

    next_cursor = None
    if len(rows) > limit:
        last_event = rows[limit - 1][0]
        next_cursor = encode_cursor(str(last_event.id), last_event.created_at)

    return InboxResponse(events=events, next_cursor=next_cursor)


@router.post("/ack", response_model=AckResponse)
async def acknowledge_events(
    ack_data: AckRequest,
    org: Annotated[Organization, Depends(get_current_org)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AckResponse:
    """Acknowledge batch of events as delivered."""
    from sqlmodel import col

    # Verify events belong to org
    verify_query = select(Event.id).where(
        col(Event.id).in_(ack_data.event_ids), Event.org_id == org.id  # type: ignore[arg-type]
    )
    result = await session.exec(verify_query)
    valid_event_ids = set(result.all())

    acknowledged = 0
    if valid_event_ids:
        # Update deliveries to DELIVERED
        update_stmt = (
            update(EventDelivery)
            .where(
                col(EventDelivery.event_id).in_(valid_event_ids),
            )
            .where(EventDelivery.status != DeliveryStatus.DELIVERED)  # type: ignore[arg-type]
            .values(
                status=DeliveryStatus.DELIVERED,
                delivered_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )
        cursor_result = await session.exec(update_stmt)  # type: ignore[arg-type]
        await session.commit()
        acknowledged = cursor_result.rowcount  # type: ignore[attr-defined]

    failed = len(ack_data.event_ids) - acknowledged
    return AckResponse(acknowledged=acknowledged, failed=failed)
