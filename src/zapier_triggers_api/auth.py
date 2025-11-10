"""Authentication and API key management."""

import secrets
from typing import Annotated

import bcrypt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from sqlmodel.ext.asyncio.session import AsyncSession

from zapier_triggers_api.database import get_session
from zapier_triggers_api.models import Organization

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def generate_api_key(prefix: str = "zap_live_") -> str:
    """Generate a secure API key with prefix."""
    random_part = secrets.token_urlsafe(48)  # 64 chars after prefix
    return f"{prefix}{random_part}"


def hash_api_key(api_key: str) -> str:
    """Hash API key with bcrypt."""
    return bcrypt.hashpw(api_key.encode(), bcrypt.gensalt()).decode()


def verify_api_key(api_key: str, hashed: str) -> bool:
    """Verify API key against hash."""
    return bcrypt.checkpw(api_key.encode(), hashed.encode())


async def get_current_org(
    api_key: Annotated[str | None, Security(api_key_header)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Organization:
    """Get current organization from API key."""
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    # Query organization by checking all hashed keys
    # In production, consider adding an index or separate key table
    from sqlmodel import select

    result = await session.execute(select(Organization))
    orgs: list[Organization] = list(result.scalars().all())

    for org in orgs:
        if verify_api_key(api_key, org.api_key_hash):
            return org

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid API key",
        headers={"WWW-Authenticate": "ApiKey"},
    )
