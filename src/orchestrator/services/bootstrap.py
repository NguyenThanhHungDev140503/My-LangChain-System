"""Service logic for bootstrapping the single admin account on empty DB startup."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.config import Settings
from orchestrator.db.models import User
from orchestrator.observability.logging import log_event


async def bootstrap_admin(session: AsyncSession, settings: Settings) -> bool:
    """Bootstrap single admin if users table is empty.

    Returns True if an admin was created, False if skipped.
    """
    stmt = select(User).limit(1)
    result = await session.execute(stmt)
    existing_user = result.scalar_one_or_none()

    if existing_user is not None:
        log_event("bootstrap.admin", status="skipped", detail={"reason": "user_exists"})
        return False

    admin = User(
        email=settings.admin_email,
        password_hash=settings.admin_password_hash,
        is_admin=True,
        is_active=True,
    )
    session.add(admin)
    await session.commit()
    log_event(
        "bootstrap.admin",
        status="created",
        detail={"email": settings.admin_email},
    )
    return True
