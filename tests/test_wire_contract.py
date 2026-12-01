"""Check real HTTP responses against an independently computed fixture result."""

from collections import Counter
from datetime import timedelta
from pathlib import Path
from subprocess import DEVNULL, Popen, TimeoutExpired
import sys
from tempfile import TemporaryDirectory
import time
from uuid import UUID

from alembic import command
from httpx import Client, HTTPTransport, RequestError
import pytest

from academy_learning import tables
from tests.support import APPLICATIONS, LEARNING, ROOT, config_for, new_test_engine
from tests.wire_app import CLOCK, GUEST, MEMBER, OTHER


def row(identity, key, **details):
    return {
        "id": UUID(int=key), "org_id": identity.org_id, "site_id": identity.site_id,
        "contact_id": identity.contact_id, "created_by": identity.contact_id,
        "deleted_at": None, **details,
    }


def lesson(identity, key, minutes, start, completed):
    return row(
        identity, key, course=f"样例课 {key}", category="虚构演示", checked_in_at=start,
        completed=completed, minutes=minutes, evaluated=completed and key % 2 == 0,
        can_evaluate=completed and key % 2 != 0,
    )


def schedule(identity, key, event, start, state):
    return row(
        identity, key, course=f"样例活动 {event}", period="虚构第 1 期", location_name="演示会场",
        starts_at=start, status=state, can_cancel=state == "registered", event_id=UUID(int=event),
    )


@pytest.fixture(scope="module")
def wire_data():
    engine = new_test_engine()
    day = timedelta(days=1)
    term_start = CLOCK - 3 * day
    history = [
        lesson(MEMBER, 100 + n, 29 + 3 * n, CLOCK - (n // 3 + 1) * day, n % 4 != 0)
        for n in range(24)
    ] + [lesson(MEMBER, key, 0, None, False) for key in (125, 126, 127)]
    with engine.begin() as conn:
        command.upgrade(config_for(conn), "head")
        conn.execute(tables.membership.insert(), [
            row(MEMBER, 200, starts_at=term_start, ends_at=CLOCK + day, quota=2, used_entitlement=4),
            row(OTHER, 201, starts_at=term_start, ends_at=CLOCK + day, quota=None, used_entitlement=0),
            row(MEMBER, 202, starts_at=CLOCK + day, ends_at=CLOCK + 10 * day, quota=50, used_entitlement=1),
        ])
        conn.execute(tables.record.insert(), [
            *history, lesson(OTHER, 128, 500, CLOCK, True), lesson(GUEST, 129, 300, CLOCK, True),
            {**lesson(MEMBER, 130, 900, CLOCK, True), "deleted_at": CLOCK},
        ])
        conn.execute(tables.schedule.insert(), [
            schedule(MEMBER, 300, 301, CLOCK + day, "registered"),
            schedule(MEMBER, 301, 301, CLOCK + day, "accepted"),
            schedule(MEMBER, 302, 302, CLOCK + 2 * day, "registered"),
            schedule(MEMBER, 303, 303, CLOCK, "registered"),
            schedule(MEMBER, 304, 304, CLOCK + day, "waitlisted"),
            {**schedule(MEMBER, 305, 305, CLOCK + day, "registered"), "deleted_at": CLOCK},
            schedule(OTHER, 306, 306, CLOCK + day, "accepted"),
            schedule(GUEST, 307, 307, CLOCK + day, "accepted"),
        ])
        conn.execute(tables.application.insert(), [
            row(MEMBER, 401, camp="虚构经营营", status="accepted", applied_at=CLOCK - day),
            row(MEMBER, 402, camp="虚构协作营", status="rejected", applied_at=CLOCK),
            row(OTHER, 403, camp="其他联系人申请", status="screening", applied_at=CLOCK),
            row(GUEST, 404, camp="访客申请", status="submitted", applied_at=CLOCK),
        ])
    try:
        yield history, term_start
    finally:
        with engine.begin() as conn:
            command.downgrade(config_for(conn), "base")
        engine.dispose()


@pytest.fixture(scope="module")
def wire(wire_data):
    with TemporaryDirectory(prefix="academy-http-", dir="/tmp") as directory:
        socket = str(Path(directory) / "api.sock")
        log = Path(directory) / "uvicorn.log"
        with log.open("w") as stderr:
            process = Popen(
                [sys.executable, "-m", "uvicorn", "tests.wire_app:create_app", "--factory",
                 "--uds", socket, "--log-level", "warning"],
                cwd=ROOT, stdout=DEVNULL, stderr=stderr,
            )
            try:
                with Client(transport=HTTPTransport(uds=socket), base_url="http://test", timeout=2) as client:
                    end = time.monotonic() + 8
                    while time.monotonic() < end and process.poll() is None:
                        try:
                            if client.get("/openapi.json").status_code == 200:
                                break
                        except RequestError:
                            pass
                        time.sleep(0.05)
                    else:
                        pytest.fail(f"Uvicorn did not start: {log.read_text()}")
                    yield client
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def as_actor(name):
    return {"Authorization": f"Bearer wire-{name}"}


def test_openapi_over_socket_names_models_and_limit(wire):
    openapi = wire.get("/openapi.json").json()
    assert set(openapi["paths"]) == {LEARNING, APPLICATIONS}
    for path in (LEARNING, APPLICATIONS):
        route = openapi["paths"][path]
        assert set(route) == {"get"} and route["get"]["security"]
        assert "401" in route["get"]["responses"]
    parameters = {x["name"]: x["schema"] for x in openapi["paths"][LEARNING]["get"]["parameters"]}
    assert parameters["limit"]["minimum"] == 1 and parameters["limit"]["maximum"] == 20
    assert parameters["limit"]["default"] == 20
    schemas = openapi["components"]["schemas"]
    expected = {
        "UpcomingCourse": {"course", "period", "starts_at", "location_name", "status", "can_cancel", "event_id"},
        "HistoryItem": {"course", "category", "checked_in_at", "completed", "hours", "evaluated", "can_evaluate"},
        "HistoryPage": {"items", "next_cursor"},
        "Summary": {"completed_count", "total_hours", "quota", "remaining"},
        "LearningResponse": {"upcoming", "history", "summary"},
        "ApplicationItem": {"id", "camp", "status", "applied_at"},
    }
    for name, fields in expected.items():
        assert set(schemas[name]["properties"]) == fields
    print("Uvicorn /openapi.json：2 个 GET、Bearer、6 组响应字段及 limit 1–20 已核对")


def test_upcoming_merges_registration_and_acceptance_filters_at_start_time(wire):
    response = wire.get(LEARNING, headers=as_actor("member"), params={"contact_id": str(OTHER.contact_id)})
    assert response.status_code == 200
    upcoming = response.json()["upcoming"]
    assert [(x["event_id"], x["status"], x["can_cancel"]) for x in upcoming] == [
        (str(UUID(int=301)), "accepted", False), (str(UUID(int=302)), "registered", True),
    ]
    assert upcoming[0]["starts_at"] == "2026-12-02T08:00:00Z"
    print("待课：同活动只出现一次并保留录取状态，恰好开课、候补、软删和他人均剔除")


def test_independent_pagination_and_membership_oracle(wire, wire_data):
    history, term_start = wire_data
    checked = sorted(
        (item for item in history if item["checked_in_at"] is not None),
        key=lambda item: (item["checked_in_at"], item["id"]),
        reverse=True,
    )
    unchecked = sorted((item for item in history if item["checked_in_at"] is None),
                      key=lambda item: item["id"], reverse=True)
    completed = [item for item in checked if item["completed"] and term_start <= item["checked_in_at"] <= CLOCK]
    total_mins = sum(item["minutes"] for item in completed)
    # One tenth of an hour is six minutes. Integer arithmetic rounds half up.
    hours = ((total_mins + 3) // 6) / 10
    expected = {"completed_count": len(completed), "total_hours": hours, "quota": 2, "remaining": 0}

    headers = as_actor("member")
    default = wire.get(LEARNING, headers=headers).json()
    assert len(default["history"]["items"]) == 20
    assert default["history"]["next_cursor"]
    assert default["summary"] == expected
    assert wire.get(LEARNING, headers=headers, params={"limit": 0}).status_code == 422
    assert wire.get(LEARNING, headers=headers, params={"limit": 21}).status_code == 422
    assert wire.get(LEARNING, headers=headers, params={"cursor": "bad-cursor"}).status_code == 422

    seen, sizes, cursors = [], [], set()
    params = {"limit": 13}
    for _ in range(4):
        response = wire.get(LEARNING, headers=headers, params=params)
        assert response.status_code == 200
        result = response.json()
        assert result["summary"] == expected
        page = result["history"]
        sizes.append(len(page["items"]))
        seen.extend(page["items"])
        if page["next_cursor"] is None:
            break
        assert page["next_cursor"] not in cursors
        cursors.add(page["next_cursor"])
        params["cursor"] = page["next_cursor"]
    assert sizes == [13, 13, 1]
    assert [item["course"] for item in seen] == [item["course"] for item in checked + unchecked]
    assert Counter(item["course"] for item in seen) == {item["course"]: 1 for item in history}
    assert all(item["checked_in_at"] is None for item in seen[-3:])
    assert [item["evaluated"] for item in seen] == [item["evaluated"] for item in checked + unchecked]
    assert [item["can_evaluate"] for item in seen] == [item["can_evaluate"] for item in checked + unchecked]
    print(f"分页 {sizes} 共 {len(seen)} 条，包含 3 条无签到时间；独立汇总 {total_mins} 分钟 = {hours:.1f} 小时")


def test_application_scope_and_guest_and_plain_member_output(wire):
    unauthorized = [wire.get(path).status_code for path in (LEARNING, APPLICATIONS)]
    assert unauthorized == [401, 401]
    invalid = wire.get(APPLICATIONS, headers=as_actor("unrecognized"))
    assert invalid.status_code == 401 and invalid.headers["WWW-Authenticate"] == "Bearer"
    member_app = wire.get(APPLICATIONS, headers=as_actor("member")).json()["items"]
    assert [x["status"] for x in member_app] == ["rejected", "accepted"]
    guest = wire.get(LEARNING, headers=as_actor("guest")).json()
    assert set(guest) == {"upcoming"} and len(guest["upcoming"]) == 1
    guest_app = wire.get(APPLICATIONS, headers=as_actor("guest")).json()["items"]
    assert [x["camp"] for x in guest_app] == ["访客申请"]
    plain = wire.get(LEARNING, headers=as_actor("other")).json()["summary"]
    assert plain == {"completed_count": 1, "total_hours": 8.3}
    print("无会话两个 GET 都为 401，普通会员无权益键，访客只见本人待课和申请")
