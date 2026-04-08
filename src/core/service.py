"""Task service — recurring task creation, update, and stop."""  # REQ-044, REQ-045, REQ-046, REQ-047

import calendar
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.models import (
    VALID_PRIORITIES,
    VALID_RECURRENCE_PATTERNS,
    RecurringTask,
    Task,
    TASK_STATUS_PENDING,
)
from src.core.schemas import (
    RecurringTaskRequest,
    TaskResponse,
    UpdateRecurrenceRequest,
)


# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------

class TaskServiceError(Exception):
    """Base error for task service."""

    def __init__(self, message: str, code: str, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class ValidationError(TaskServiceError):
    """Raised on invalid input."""
    def __init__(self, message: str) -> None:
        super().__init__(message, "VALIDATION_ERROR", 400)


class NotFoundError(TaskServiceError):
    """Raised when a resource is not found."""
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(message, "NOT_FOUND", 404)


class ForbiddenError(TaskServiceError):
    """Raised when user lacks access."""
    def __init__(self, message: str = "Access denied") -> None:
        super().__init__(message, "FORBIDDEN", 403)


# ---------------------------------------------------------------------------
# Helpers — pure functions
# ---------------------------------------------------------------------------

def _parse_iso_date(value: str, field_name: str) -> datetime:
    """Parse ISO 8601 date string to datetime."""  # REQ-045
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError) as exc:
        raise ValidationError(
            f"Invalid date format for {field_name}: {value}"
        ) from exc


def _add_months(dt: datetime, months: int) -> datetime:
    """Add calendar months to a datetime (stdlib only)."""
    month = dt.month - 1 + months
    year = dt.year + month // 12
    month = month % 12 + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def _compute_due_date(
    start_date: datetime,
    pattern: str,
    interval: int,
) -> datetime:
    """Compute the first task due date from recurrence settings."""  # REQ-045
    if pattern == "daily":
        return start_date + timedelta(days=interval)
    if pattern == "weekly":
        return start_date + timedelta(weeks=interval)
    if pattern == "monthly":
        return _add_months(start_date, interval)
    if pattern == "yearly":
        return _add_months(start_date, interval * 12)
    return start_date  # fallback


def _build_task_response(
    task: Task,
    recurring: RecurringTask | None = None,
) -> TaskResponse:
    """Build TaskResponse from ORM model."""  # REQ-044
    is_recurring = recurring is not None
    return TaskResponse(
        id=str(task.id),
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        due_date=task.due_date.isoformat() if task.due_date else None,
        category_id=str(task.category_id) if task.category_id else None,
        tag_ids=[],
        user_id=str(task.user_id),
        is_recurring=is_recurring,
        recurrence_pattern=(
            recurring.recurrence_pattern if recurring else None
        ),
        recurrence_interval=(
            recurring.recurrence_config.get("interval", 1)
            if recurring and recurring.recurrence_config
            else None
        ),
        created_at=task.created_at.isoformat(),
        updated_at=task.updated_at.isoformat(),
    )


def _validate_recurring_request(payload: RecurringTaskRequest) -> None:
    """Validate recurring task request fields."""  # REQ-045
    if payload.priority not in VALID_PRIORITIES:
        raise ValidationError(
            f"Invalid priority '{payload.priority}'. "
            f"Must be one of: {', '.join(sorted(VALID_PRIORITIES))}"
        )
    if payload.recurrence_pattern not in VALID_RECURRENCE_PATTERNS:
        raise ValidationError(
            f"Invalid recurrence pattern '{payload.recurrence_pattern}'. "
            f"Must be one of: {', '.join(sorted(VALID_RECURRENCE_PATTERNS))}"
        )


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------

async def create_recurring_task(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: RecurringTaskRequest,
) -> TaskResponse:
    """Create a recurring task and its first task instance."""  # REQ-044, REQ-045
    _validate_recurring_request(payload)

    start_date = _parse_iso_date(payload.start_date, "start_date")
    end_date = (
        _parse_iso_date(payload.end_date, "end_date")
        if payload.end_date
        else None
    )

    if end_date and end_date <= start_date:
        raise ValidationError("end_date must be after start_date")

    category_id = (
        uuid.UUID(payload.category_id) if payload.category_id else None
    )

    # Create the recurring task pattern  # REQ-045
    recurring = RecurringTask(
        id=uuid.uuid4(),
        user_id=user_id,
        title=payload.title,
        description=payload.description,
        category_id=category_id,
        priority=payload.priority,
        recurrence_pattern=payload.recurrence_pattern,
        recurrence_config={
            "interval": payload.recurrence_interval,
            "recurring_task_id": None,  # will be updated below
        },
        start_date=start_date,
        end_date=end_date,
        is_active=True,
    )
    db.add(recurring)
    await db.flush()

    # Update config with self-reference
    recurring.recurrence_config = {
        "interval": payload.recurrence_interval,
        "recurring_task_id": str(recurring.id),
    }

    # Create the first task instance  # REQ-044
    due_date = _compute_due_date(
        start_date, payload.recurrence_pattern, payload.recurrence_interval
    )
    now = datetime.now(timezone.utc)
    task = Task(
        id=uuid.uuid4(),
        user_id=user_id,
        title=payload.title,
        description=payload.description,
        category_id=category_id,
        priority=payload.priority,
        status=TASK_STATUS_PENDING,
        due_date=due_date,
    )
    db.add(task)

    recurring.last_generated_at = now
    await db.flush()

    return _build_task_response(task, recurring)


async def update_recurrence(
    db: AsyncSession,
    user_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: UpdateRecurrenceRequest,
) -> TaskResponse:
    """Update recurrence settings for a recurring task."""  # REQ-046
    recurring = await _get_recurring_task_for_user(db, task_id, user_id)

    if payload.recurrence_pattern is not None:
        if payload.recurrence_pattern not in VALID_RECURRENCE_PATTERNS:
            raise ValidationError(
                f"Invalid recurrence pattern "
                f"'{payload.recurrence_pattern}'. "
                f"Must be one of: "
                f"{', '.join(sorted(VALID_RECURRENCE_PATTERNS))}"
            )
        recurring.recurrence_pattern = payload.recurrence_pattern

    config = dict(recurring.recurrence_config or {})
    if payload.recurrence_interval is not None:
        config["interval"] = payload.recurrence_interval
    recurring.recurrence_config = config

    if payload.start_date is not None:
        recurring.start_date = _parse_iso_date(
            payload.start_date, "start_date"
        )

    if payload.end_date is not None:
        recurring.end_date = _parse_iso_date(payload.end_date, "end_date")

    now = datetime.now(timezone.utc)
    recurring.updated_at = now
    await db.flush()

    # Return the latest task linked to this recurrence
    task = await _get_latest_task(db, user_id, recurring)
    return _build_task_response(task, recurring)


async def stop_recurrence(
    db: AsyncSession,
    user_id: uuid.UUID,
    task_id: uuid.UUID,
) -> None:
    """Stop recurrence for a recurring task."""  # REQ-047
    recurring = await _get_recurring_task_for_user(db, task_id, user_id)
    recurring.is_active = False
    recurring.updated_at = datetime.now(timezone.utc)
    await db.flush()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _get_recurring_task_for_user(
    db: AsyncSession,
    recurring_id: uuid.UUID,
    user_id: uuid.UUID,
) -> RecurringTask:
    """Fetch a recurring task, ensuring it belongs to the user."""
    result = await db.execute(
        select(RecurringTask).where(RecurringTask.id == recurring_id)
    )
    recurring = result.scalar_one_or_none()
    if recurring is None:
        raise NotFoundError("Recurring task not found")
    if recurring.user_id != user_id:
        raise ForbiddenError(
            "You do not have access to this recurring task"
        )
    if not recurring.is_active:
        raise ValidationError("Recurrence is already stopped")
    return recurring


async def _get_latest_task(
    db: AsyncSession,
    user_id: uuid.UUID,
    recurring: RecurringTask,
) -> Task:
    """Get the most recent task generated from a recurring pattern."""
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.title == recurring.title,
        )
        .order_by(Task.created_at.desc())
        .limit(1)
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise NotFoundError(
            "No task instance found for this recurring pattern"
        )
    return task
