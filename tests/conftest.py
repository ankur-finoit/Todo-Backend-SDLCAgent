"""Shared test fixtures for STORY-001 auth tests."""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.database.base import Base, get_db
from src.modules.auth.models import EmailConfirmationToken, RefreshToken, User
from src.core.models import Task, RecurringTask
from src.main import app

# Use in-memory SQLite for test isolation
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


def _ensure_tz_aware(dt):
    """Make a naive datetime timezone-aware (UTC) for SQLite compat."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _fixup_datetimes_on_load(target, _context):
    """SQLAlchemy 'load' event: add UTC tzinfo to naive datetimes from SQLite."""
    for attr in ("created_at", "updated_at", "expires_at", "used_at",
                 "email_confirmed_at", "last_login_at", "deactivated_at"):
        val = getattr(target, attr, None)
        if val is not None and isinstance(val, datetime) and val.tzinfo is None:
            object.__setattr__(target, attr, val.replace(tzinfo=timezone.utc))


# Register load events for ORM models so SQLite naive datetimes get tz info
event.listen(User, "load", _fixup_datetimes_on_load)
event.listen(EmailConfirmationToken, "load", _fixup_datetimes_on_load)
event.listen(RefreshToken, "load", _fixup_datetimes_on_load)
event.listen(Task, "load", _fixup_datetimes_on_load)
event.listen(RecurringTask, "load", _fixup_datetimes_on_load)


@pytest.fixture(scope="session")
def event_loop():
    """Create a single event loop for the entire test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture()
async def async_engine():
    """Create a fresh async engine per test."""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture()
async def db_session(async_engine):
    """Yield an async session bound to the test engine, rolled back after each test."""
    session_factory = async_sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture()
async def client(async_engine):
    """HTTPX async client wired to the FastAPI app with test DB override."""
    session_factory = async_sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _override_get_db():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()


def make_register_payload(**overrides) -> dict:
    """Build a unique registration payload. Override any field via kwargs."""
    uid = uuid4().hex[:8]
    defaults = {
        "email": f"user_{uid}@example.com",
        "username": f"user_{uid}",
        "password": "SecurePass123!",
        "full_name": f"Test User {uid}",
    }
    defaults.update(overrides)
    return defaults
