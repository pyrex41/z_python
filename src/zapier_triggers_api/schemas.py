"""Request/Response schemas."""

from uuid import UUID

from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    """Event creation request."""

    type: str = Field(..., max_length=255, description="Event type identifier")
    data: dict = Field(..., description="Event payload data")
    dedup_id: str | None = Field(None, max_length=255, description="Deduplication ID")


class EventResponse(BaseModel):
    """Event creation response."""

    id: UUID
    type: str
    created_at: str
    status: str = "pending"
