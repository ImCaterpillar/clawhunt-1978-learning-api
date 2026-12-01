"""Academy self-service routes backed by SQLAlchemy 2 and PostgreSQL."""

from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Engine, func, or_, select, tuple_

from .schemas import ApplicationsResponse, LearningResponse
from .tables import application, membership, record, schedule


@dataclass(frozen=True)
class Principal:
    org_id: UUID
    site_id: UUID
    contact_id: UUID


def _visible(table, principal):
    return (
        table.c.org_id == principal.org_id,
        table.c.site_id == principal.site_id,
        table.c.contact_id == principal.contact_id,
        table.c.deleted_at.is_(None),
    )


def _hours(minutes):
    return float((Decimal(minutes) / 60).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _decode_cursor(cursor):
    try:
        timestamp, record_id = b64decode(cursor, altchars=b"-_", validate=True).decode().split("|", 1)
        at = datetime.fromisoformat(timestamp) if timestamp else None
        if at is not None and at.utcoffset() is None:
            raise ValueError("missing time zone")
        return (at.astimezone(timezone.utc) if at is not None else None), UUID(record_id)
    except (ValueError, OverflowError, Base64Error) as error:
        raise HTTPException(status_code=422, detail="无效的学习记录游标") from error


def _encode_cursor(row):
    at = row["checked_in_at"]
    timestamp = at.astimezone(timezone.utc).isoformat() if at is not None else ""
    key = f"{timestamp}|{row['id']}"
    return urlsafe_b64encode(key.encode()).decode("ascii")


def _result_row(row, timestamp_field):
    result = dict(row)
    if result[timestamp_field] is not None:
        result[timestamp_field] = result[timestamp_field].astimezone(timezone.utc)
    return result


def _upcoming(conn, principal, now):
    col = schedule.c
    visible = select(
        col.course, col.period, col.starts_at, col.location_name, col.status, col.can_cancel, col.event_id,
    ).where(
        *_visible(schedule, principal), col.starts_at > now, col.status.in_(("registered", "accepted")),
    ).distinct(col.event_id).order_by(
        col.event_id, (col.status == "accepted").desc(), col.updated_at.desc(), col.id.desc(),
    ).subquery()
    query = select(visible).order_by(visible.c.starts_at, visible.c.event_id)
    return [_result_row(row, "starts_at") for row in conn.execute(query).mappings()]


def _history(conn, principal, limit, boundary):
    col = record.c
    query = select(
        col.id, col.course, col.category, col.checked_in_at, col.completed,
        col.minutes, col.evaluated, col.can_evaluate,
    ).where(*_visible(record, principal))
    if boundary is not None:
        at, record_id = boundary
        if at is None:
            query = query.where(col.checked_in_at.is_(None), col.id < record_id)
        else:
            query = query.where(
                or_(tuple_(col.checked_in_at, col.id) < tuple_(at, record_id), col.checked_in_at.is_(None))
            )
    query = query.order_by(col.checked_in_at.desc().nulls_last(), col.id.desc()).limit(limit + 1)
    rows = conn.execute(query).mappings().all()
    items = []
    for row in rows[:limit]:
        item = _result_row(row, "checked_in_at")
        del item["id"]
        item["hours"] = _hours(item.pop("minutes"))
        items.append(item)
    return {"items": items, "next_cursor": _encode_cursor(rows[limit - 1]) if len(rows) > limit else None}


def _summary(conn, principal, current, now):
    count, minutes = conn.execute(
        select(func.count(), func.coalesce(func.sum(record.c.minutes), 0))
        .select_from(record)
        .where(*_visible(record, principal), record.c.completed.is_(True),
               record.c.checked_in_at.between(current["starts_at"], now))
    ).one()
    result = {"completed_count": count, "total_hours": _hours(minutes)}
    if current["quota"] is not None:
        result["quota"] = current["quota"]
        result["remaining"] = max(0, current["quota"] - current["used_entitlement"])
    return result


def create_router(
    engine: Engine,
    authenticated_contact: Callable[..., Principal],
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
):
    """Mount with the S3-MINI dependency that resolves a verified principal."""
    router = APIRouter(prefix="/api/mini/academy/me")
    snapshot_db = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)

    auth_errors = {401: {"description": "需要有效的联系人登录会话"}}

    @router.get(
        "/learning", response_model=LearningResponse, response_model_exclude_unset=True, responses=auth_errors,
    )
    def learning(
        principal: Annotated[Principal, Depends(authenticated_contact)],
        limit: Annotated[int, Query(ge=1, le=20)] = 20,
        cursor: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ):
        now = clock()
        boundary = _decode_cursor(cursor) if cursor is not None else None
        term = membership.c
        term_query = select(term.starts_at, term.quota, term.used_entitlement).where(
            *_visible(membership, principal), term.starts_at <= now, term.ends_at > now,
        ).order_by(term.starts_at.desc(), term.id.desc()).limit(1)

        with snapshot_db.connect() as conn:
            response = {"upcoming": _upcoming(conn, principal, now)}
            current = conn.execute(term_query).mappings().first()
            if current is not None:
                response["history"] = _history(conn, principal, limit, boundary)
                response["summary"] = _summary(conn, principal, current, now)
        return response

    @router.get("/applications", response_model=ApplicationsResponse, responses=auth_errors)
    def applications(principal: Annotated[Principal, Depends(authenticated_contact)]):
        col = application.c
        query = select(col.id, col.camp, col.status, col.applied_at).where(
            *_visible(application, principal),
        ).order_by(col.applied_at.desc(), col.id.desc())
        with snapshot_db.connect() as conn:
            return {"items": [_result_row(row, "applied_at") for row in conn.execute(query).mappings()]}

    return router
