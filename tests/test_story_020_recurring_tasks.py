"""Tests for STORY-020: Recurring task creation, update, and stop.

Covers:
- POST /tasks/recurring (201)
- PUT /tasks/{id}/recurrence (200)
- DELETE /tasks/{id}/recurrence (204)
- Auth boundaries (401 for unauthenticated)
- Validation errors (400)
- Not found (404)
- Forbidden (403)
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from src.core.models import (
    VALID_PRIORITIES,
    VALID_RECURRENCE_PATTERNS,
    PRIORITY_MEDIUM,
    RECURRENCE_DAILY,
    RECURRENCE_WEEKLY,
    RECURRENCE_MONTHLY,
    RECURRENCE_YEARLY,
    TASK_STATUS_PENDING,
    RecurringTask,
    Task,
)
from src.database.config import settings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_access_token(user_id: uuid.UUID) -> str:
    """Create a valid JWT access token for the given user."""
    payload = {
        "sub": str(user_id),
        "type": "access",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _auth_header(user_id: uuid.UUID) -> dict:
    return {"Authorization": f"Bearer {_make_access_token(user_id)}"}


def _make_recurring_payload(**overrides) -> dict:
    """Build a valid recurring task request payload."""
    uid = uuid.uuid4().hex[:8]
    defaults = {
        "title": f"Recurring Task {uid}",
        "description": f"Description {uid}",
        "priority": PRIORITY_MEDIUM,
        "category_id": None,
        "recurrence_pattern": RECURRENCE_DAILY,
        "recurrence_interval": 1,
        "start_date": "2026-05-01T00:00:00+00:00",
        "end_date": None,
    }
    defaults.update(overrides)
    return defaults


# ---------------------------------------------------------------------------
# POST /tasks/recurring — Create recurring task
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestCreateRecurringTask:
    """AC: Create recurring task with recurrence pattern; first instance created."""

    async def test_create_recurring_task_returns_201(self, client, db_session):
        """REQ-044: Authenticated user creates recurring task → 201 with task details."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload()

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        assert body["title"] == payload["title"]
        assert body["is_recurring"] is True
        assert body["recurrence_pattern"] == RECURRENCE_DAILY
        assert body["recurrence_interval"] == 1
        assert body["user_id"] == str(user_id)
        assert body["status"] == TASK_STATUS_PENDING

    async def test_create_recurring_task_has_due_date(self, client):
        """REQ-045: First task instance gets computed due_date from pattern."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_interval=3,
            start_date="2026-06-01T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        assert body["due_date"] is not None
        # daily interval=3 → due_date = start + 3 days
        due = datetime.fromisoformat(body["due_date"])
        expected = datetime(2026, 6, 4, tzinfo=timezone.utc)
        assert due == expected

    async def test_create_weekly_recurring_task(self, client):
        """REQ-045: Weekly recurrence computes due_date correctly."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            recurrence_pattern=RECURRENCE_WEEKLY,
            recurrence_interval=2,
            start_date="2026-06-01T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        due = datetime.fromisoformat(body["due_date"])
        # weekly interval=2 → start + 14 days
        expected = datetime(2026, 6, 15, tzinfo=timezone.utc)
        assert due == expected

    async def test_create_monthly_recurring_task(self, client):
        """REQ-045: Monthly recurrence computes due_date correctly."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            recurrence_pattern=RECURRENCE_MONTHLY,
            recurrence_interval=1,
            start_date="2026-01-31T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        due = datetime.fromisoformat(body["due_date"])
        # Jan 31 + 1 month → Feb 28 (2026 is not a leap year)
        assert due.month == 2
        assert due.day == 28

    async def test_create_recurring_with_end_date(self, client):
        """REQ-044: Recurring task with end_date is accepted."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            start_date="2026-05-01T00:00:00+00:00",
            end_date="2026-12-31T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201

    async def test_create_recurring_with_category(self, client):
        """REQ-044: Recurring task with category_id."""
        user_id = uuid.uuid4()
        cat_id = str(uuid.uuid4())
        payload = _make_recurring_payload(category_id=cat_id)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        assert body["category_id"] == cat_id

    async def test_create_recurring_response_has_required_fields(self, client):
        """REQ-044: Response matches Task schema from contracts.md."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload()

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        body = resp.json()
        required_fields = {
            "id", "title", "description", "status", "priority",
            "due_date", "category_id", "tag_ids", "user_id",
            "is_recurring", "recurrence_pattern", "recurrence_interval",
            "created_at", "updated_at",
        }
        assert required_fields.issubset(body.keys())

    async def test_create_recurring_unauthenticated_returns_401(self, client):
        """Auth boundary: No token → 401."""
        payload = _make_recurring_payload()

        resp = await client.post("/tasks/recurring", json=payload)

        assert resp.status_code in (401, 403)

    async def test_create_recurring_invalid_token_returns_401(self, client):
        """Auth boundary: Invalid JWT → 401."""
        payload = _make_recurring_payload()

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers={"Authorization": "Bearer invalid.token.here"},
        )

        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Validation errors — POST /tasks/recurring
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestCreateRecurringValidation:
    """AC: Recurrence pattern validation."""

    async def test_invalid_priority_returns_400(self, client):
        """REQ-045: Invalid priority is rejected."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(priority="urgent")

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400

    async def test_invalid_recurrence_pattern_returns_400(self, client):
        """REQ-045: Invalid recurrence pattern is rejected."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(recurrence_pattern="biweekly")

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400

    async def test_end_date_before_start_date_returns_400(self, client):
        """REQ-045: end_date <= start_date is rejected."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(
            start_date="2026-06-01T00:00:00+00:00",
            end_date="2026-05-01T00:00:00+00:00",
        )

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400

    async def test_invalid_start_date_format_returns_400(self, client):
        """REQ-045: Malformed date string is rejected."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(start_date="not-a-date")

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400

    async def test_missing_title_returns_422(self, client):
        """Pydantic validation: missing required field."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload()
        del payload["title"]

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 422

    async def test_interval_zero_returns_422(self, client):
        """Pydantic validation: recurrence_interval must be >= 1."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(recurrence_interval=0)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 422

    @pytest.mark.parametrize("pattern", list(VALID_RECURRENCE_PATTERNS))
    async def test_all_valid_patterns_accepted(self, client, pattern):
        """REQ-045: All valid recurrence patterns are accepted."""
        user_id = uuid.uuid4()
        payload = _make_recurring_payload(recurrence_pattern=pattern)

        resp = await client.post(
            "/tasks/recurring",
            json=payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 201
        assert resp.json()["recurrence_pattern"] == pattern


# ---------------------------------------------------------------------------
# PUT /tasks/{id}/recurrence — Update recurrence
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestUpdateRecurrence:
    """AC: Users can update recurrence settings."""

    async def test_update_recurrence_returns_200(self, client, db_session):
        """REQ-046: Update recurrence settings returns 200 with updated task."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        # Create recurring task directly in DB
        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            description="Test desc",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1, "recurring_task_id": None},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)

        task = Task(
            id=uuid.uuid4(),
            user_id=user_id,
            title=recurring.title,
            priority=PRIORITY_MEDIUM,
            status=TASK_STATUS_PENDING,
            due_date=now + timedelta(days=1),
            created_at=now,
            updated_at=now,
        )
        db_session.add(task)
        await db_session.commit()

        update_payload = {
            "recurrence_pattern": RECURRENCE_WEEKLY,
            "recurrence_interval": 2,
        }

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json=update_payload,
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["recurrence_pattern"] == RECURRENCE_WEEKLY
        assert body["recurrence_interval"] == 2
        assert body["is_recurring"] is True

    async def test_update_recurrence_start_date(self, client, db_session):
        """REQ-046: Update start_date of recurrence."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)

        task = Task(
            id=uuid.uuid4(),
            user_id=user_id,
            title=recurring.title,
            priority=PRIORITY_MEDIUM,
            status=TASK_STATUS_PENDING,
            due_date=now + timedelta(days=1),
            created_at=now,
            updated_at=now,
        )
        db_session.add(task)
        await db_session.commit()

        new_start = "2026-07-01T00:00:00+00:00"
        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"start_date": new_start},
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 200

    async def test_update_recurrence_not_found_returns_404(self, client):
        """REQ-046: Non-existent recurring task → 404."""
        user_id = uuid.uuid4()
        fake_id = uuid.uuid4()

        resp = await client.put(
            f"/tasks/{fake_id}/recurrence",
            json={"recurrence_pattern": RECURRENCE_WEEKLY},
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 404

    async def test_update_recurrence_forbidden_returns_403(self, client, db_session):
        """REQ-046: Updating another user's recurring task → 403."""
        owner_id = uuid.uuid4()
        other_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=owner_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)
        await db_session.commit()

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"recurrence_pattern": RECURRENCE_WEEKLY},
            headers=_auth_header(other_id),
        )

        assert resp.status_code == 403

    async def test_update_recurrence_invalid_pattern_returns_400(self, client, db_session):
        """REQ-046: Invalid recurrence pattern in update → 400."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)

        task = Task(
            id=uuid.uuid4(),
            user_id=user_id,
            title=recurring.title,
            priority=PRIORITY_MEDIUM,
            status=TASK_STATUS_PENDING,
            due_date=now + timedelta(days=1),
            created_at=now,
            updated_at=now,
        )
        db_session.add(task)
        await db_session.commit()

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"recurrence_pattern": "biweekly"},
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400

    async def test_update_recurrence_unauthenticated_returns_401(self, client):
        """Auth boundary: No token → 401."""
        fake_id = uuid.uuid4()

        resp = await client.put(
            f"/tasks/{fake_id}/recurrence",
            json={"recurrence_pattern": RECURRENCE_WEEKLY},
        )

        assert resp.status_code in (401, 403)

    async def test_update_stopped_recurrence_returns_400(self, client, db_session):
        """REQ-046: Updating a stopped recurrence → 400."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=False,  # Already stopped
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)
        await db_session.commit()

        resp = await client.put(
            f"/tasks/{recurring.id}/recurrence",
            json={"recurrence_pattern": RECURRENCE_WEEKLY},
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# DELETE /tasks/{id}/recurrence — Stop recurrence
# ---------------------------------------------------------------------------


@pytest.mark.story("STORY-020")
class TestStopRecurrence:
    """AC: Users can stop recurrence."""

    async def test_stop_recurrence_returns_204(self, client, db_session):
        """REQ-047: Stop an active recurrence → 204."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)
        await db_session.commit()

        resp = await client.delete(
            f"/tasks/{recurring.id}/recurrence",
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 204

    async def test_stop_recurrence_sets_inactive(self, client, db_session):
        """REQ-047: After stop, recurring task is_active = False."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)
        await db_session.commit()

        resp = await client.delete(
            f"/tasks/{recurring.id}/recurrence",
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 204

        # Verify in DB
        await db_session.refresh(recurring)
        assert recurring.is_active is False

    async def test_stop_recurrence_not_found_returns_404(self, client):
        """REQ-047: Non-existent recurring task → 404."""
        user_id = uuid.uuid4()
        fake_id = uuid.uuid4()

        resp = await client.delete(
            f"/tasks/{fake_id}/recurrence",
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 404

    async def test_stop_recurrence_forbidden_returns_403(self, client, db_session):
        """REQ-047: Stopping another user's recurrence → 403."""
        owner_id = uuid.uuid4()
        other_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=owner_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)
        await db_session.commit()

        resp = await client.delete(
            f"/tasks/{recurring.id}/recurrence",
            headers=_auth_header(other_id),
        )

        assert resp.status_code == 403

    async def test_stop_already_stopped_returns_400(self, client, db_session):
        """REQ-047: Stopping an already-stopped recurrence → 400."""
        user_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        recurring = RecurringTask(
            id=uuid.uuid4(),
            user_id=user_id,
            title=f"Recurring {uuid.uuid4().hex[:8]}",
            priority=PRIORITY_MEDIUM,
            recurrence_pattern=RECURRENCE_DAILY,
            recurrence_config={"interval": 1},
            start_date=now,
            is_active=False,
            created_at=now,
            updated_at=now,
        )
        db_session.add(recurring)
        await db_session.commit()

        resp = await client.delete(
            f"/tasks/{recurring.id}/recurrence",
            headers=_auth_header(user_id),
        )

        assert resp.status_code == 400

    async def test_stop_recurrence_unauthenticated_returns_401(self, client):
        """Auth boundary: No token → 401."""
        fake_id = uuid.uuid4()

        resp = await client.delete(f"/tasks/{fake_id}/recurrence")

        assert resp.status_code in (401, 403)
