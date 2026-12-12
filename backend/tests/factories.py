import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.auth import service
from app.modules.auth.schemas import UserOut

DEFAULT_PASSWORD = "correct-horse-1"  # noqa: S105


async def make_user(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str | None = None,
    name: str = "Test User",
    password: str | None = DEFAULT_PASSWORD,
    verified: bool = True,
) -> UserOut:
    """Create a user through the auth service (committed to the test savepoint)."""
    user = await service.create_user(
        db,
        settings,
        email=email or f"user-{uuid.uuid4().hex[:12]}@example.com",
        name=name,
        password=password,
        verified=verified,
    )
    await db.commit()
    return user
