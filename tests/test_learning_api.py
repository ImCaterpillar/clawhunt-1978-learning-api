"""Exercise the two HTTP routes, migration and PostgreSQL queries together."""

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from alembic import command
from httpx import ASGITransport, AsyncClient
from sqlalchemy import inspect, text

from academy_learning import tables
from academy_learning.api import Principal
from tests.support import APPLICATIONS, LEARNING, config_for, fixture_app, new_test_engine

NOW = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
DAY = timedelta(days=1)

A = Principal(UUID(int=1), UUID(int=2), UUID(int=10))
B = Principal(A.org_id, A.site_id, UUID(int=11))
GUEST = Principal(A.org_id, A.site_id, UUID(int=12))
VISITOR = Principal(A.org_id, A.site_id, UUID(int=13))
OTHER_SITE = Principal(A.org_id, UUID(int=3), A.contact_id)
OTHER_ORG = Principal(UUID(int=4), A.site_id, A.contact_id)
FIXTURE_TOKENS = {"test-a": A, "test-b": B, "test-guest": GUEST, "test-visitor": VISITOR}


def _row(principal, id_, **values):
    return dict(
        id=UUID(int=id_), org_id=principal.org_id, site_id=principal.site_id,
        contact_id=principal.contact_id, created_by=principal.contact_id,
        deleted_at=None, **values,
    )


def _record(principal, id_, name, minutes, *, offset=-1, completed=True):
    return _row(
        principal, id_, course=name, category="虚构课程", checked_in_at=NOW + offset * DAY,
        minutes=minutes, completed=completed, evaluated=False, can_evaluate=completed,
    )


def _schedule(principal, id_, name, status, offset):
    return _row(
        principal, id_, course=name, period="试验期", starts_at=NOW + offset * DAY,
        location_name="虚构会场", status=status, can_cancel=status == "registered",
        event_id=UUID(int=id_ + 1000),
    )


def _application(principal, id_, name, status):
    return _row(principal, id_, camp=name, status=status, applied_at=NOW - DAY)


def _membership(principal, id_, quota, used=0, *, end=20):
    return _row(
        principal, id_, quota=quota, used_entitlement=used,
        starts_at=NOW - 20 * DAY, ends_at=NOW + end * DAY,
    )


@pytest.fixture(scope="module")
def pg_engine():
    engine = new_test_engine()
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def academy(pg_engine):
    with pg_engine.begin() as conn:
        command.upgrade(config_for(conn), "head")
        conn.execute(tables.schedule.insert(), [
            _schedule(A, 20, "甲较晚的训练营", "accepted", 3),
            _schedule(A, 21, "甲先开课", "registered", 1),
            _schedule(A, 22, "已取消", "cancelled", 2),
            _schedule(A, 23, "已开课", "registered", -1),
            _schedule(A, 24, "待审批", "submitted", 1),
            _schedule(B, 25, "乙专属待上课", "accepted", 1),
            _schedule(GUEST, 26, "访客待上课", "accepted", 1),
            _schedule(OTHER_SITE, 27, "不同会所待上课", "registered", 1),
            _schedule(OTHER_ORG, 28, "不同组织待上课", "registered", 1),
            _schedule(VISITOR, 29, "初次来访待课", "registered", 2),
        ])
        conn.execute(tables.record.insert(), [
            _record(A, 40, "甲六十", 60),
            _record(A, 41, "甲九十", 90),
            _record(A, 42, "甲旧会期", 200, offset=-30),
            _record(A, 43, "甲未完成", 600, offset=-5, completed=False),
            {**_record(A, 44, "已删除记录", 400), "deleted_at": NOW},
            _record(B, 45, "乙专属记录", 240),
            _record(GUEST, 46, "访客旧记录", 900),
            _record(OTHER_ORG, 47, "不同组织记录", 1000),
            _record(OTHER_SITE, 48, "不同会所记录", 1000),
            _record(VISITOR, 49, "旧签到", 180),
        ])
        conn.execute(tables.application.insert(), [
            _application(A, 60, "甲筛选中", "screening"),
            _application(A, 61, "甲已录取", "accepted"),
            _application(B, 62, "乙专属申请", "rejected"),
            _application(GUEST, 63, "访客申请", "submitted"),
            _application(OTHER_SITE, 64, "不同会所申请", "accepted"),
            {**_application(A, 65, "已删除申请", "accepted"), "deleted_at": NOW},
            _application(VISITOR, 66, "初次来访申请", "accepted"),
            _application(OTHER_ORG, 67, "不同组织申请", "accepted"),
        ])
        conn.execute(tables.membership.insert(), [
            _membership(A, 70, 6, 2), _membership(B, 71, None),
            _membership(GUEST, 72, 10, end=0),
        ])
    try:
        yield pg_engine
    finally:
        with pg_engine.begin() as conn:
            command.downgrade(config_for(conn), "base")


@pytest.fixture(scope="module")
def client(academy):
    app = fixture_app(academy, FIXTURE_TOKENS, NOW)

    class Client:
        def get(self, path, **kwargs):
            async def request():
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
                    return await http.get(path, **kwargs)

            return asyncio.run(request())

    return Client()


def _as(token):
    return {"Authorization": f"Bearer test-{token}"}


def test_real_postgres16_schema(academy):
    with academy.connect() as conn:
        assert conn.scalar(text("SHOW server_version_num")).startswith("16")
        for table in tables.metadata.tables:
            assert {
                "id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at",
            } <= {c["name"] for c in inspect(conn).get_columns(table)}
        assert "academy_history_cursor" in {
            i["name"] for i in inspect(conn).get_indexes(tables.record.name)
        }


def test_verified_principal_scopes_all_three_lists(client):
    response = client.get(LEARNING, headers=_as("a"), params={"contact_id": str(B.contact_id)})
    assert response.status_code == 200
    data = response.json()
    assert [row["course"] for row in data["upcoming"]] == ["甲先开课", "甲较晚的训练营"]
    assert data["upcoming"][0] == {
        "course": "甲先开课", "period": "试验期", "starts_at": "2026-12-02T08:00:00Z",
        "location_name": "虚构会场", "status": "registered", "can_cancel": True,
        "event_id": str(UUID(int=1021)),
    }
    history = data["history"]["items"]
    assert [row["course"] for row in history] == [
        "甲九十", "甲六十", "甲未完成", "甲旧会期",
    ]
    assert history[0] == {
        "course": "甲九十", "category": "虚构课程", "checked_in_at": "2026-11-30T08:00:00Z",
        "completed": True, "evaluated": False, "can_evaluate": True, "hours": 1.5,
    }
    applications = client.get(
        APPLICATIONS, headers=_as("a"), params={"contact_id": str(B.contact_id)},
    ).json()["items"]
    assert [(item["camp"], item["status"]) for item in applications] == [("甲已录取", "accepted"), ("甲筛选中", "screening")]
    assert client.get(LEARNING).status_code == 401
    assert client.get(APPLICATIONS, headers=_as("unknown")).status_code == 401
    print(f"可见记录 甲待课={len(data['upcoming'])} 甲历史={len(data['history']['items'])} 甲申请={len(applications)}")


def test_150_minutes_and_member_specific_entitlements(client):
    result = client.get(LEARNING, headers=_as("a"), params={"limit": 1}).json()
    assert result["summary"] == {"completed_count": 2, "total_hours": 2.5, "quota": 6, "remaining": 4}
    assert result["history"]["items"][0]["hours"] == 1.5
    assert client.get(LEARNING, headers=_as("b")).json()["summary"] == {
        "completed_count": 1, "total_hours": 4.0,
    }
    print(f"150 分钟会籍汇总 = {result['summary']}")


@pytest.mark.parametrize(
    ("token", "course", "camp"),
    [("visitor", "初次来访待课", "初次来访申请"), ("guest", "访客待上课", "访客申请")],
    ids=["never_member", "expired_membership"],
)
def test_nonmember_sees_only_upcoming_and_own_applications(client, token, course, camp):
    response = client.get(LEARNING, headers=_as(token))
    assert response.status_code == 200
    learning = response.json()
    assert learning.get("summary") is None and learning.get("history") is None
    assert set(learning) == {"upcoming"}
    assert [item["course"] for item in learning["upcoming"]] == [course]
    response = client.get(APPLICATIONS, headers=_as(token))
    assert response.status_code == 200
    applications = response.json()["items"]
    assert [item["camp"] for item in applications] == [camp]
    print(f"{token} HTTP 200，学习键 = {list(learning)}，本人申请 = {len(applications)}")


def test_same_timestamp_pages_in_uuid_order_without_loss_or_duplication(client):
    params = {"limit": 1}
    seen = []
    for _ in range(4):
        history = client.get(LEARNING, headers=_as("a"), params=params).json()["history"]
        seen.append(history["items"][0])
        if history["next_cursor"] is not None:
            params["cursor"] = history["next_cursor"]
    assert history["next_cursor"] is None
    assert seen[0]["checked_in_at"] == seen[1]["checked_in_at"]
    assert [item["course"] for item in seen] == ["甲九十", "甲六十", "甲未完成", "甲旧会期"]
    assert client.get(LEARNING, headers=_as("a"), params={"limit": 21}).status_code == 422
    assert client.get(LEARNING, headers=_as("a"), params={"cursor": "invalid"}).status_code == 422
    print(f"limit=1 翻到 {len(seen)} 条不重复历史，首两条签到时间 = {seen[0]['checked_in_at']}")
