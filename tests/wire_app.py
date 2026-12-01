"""Uvicorn factory for the fictional socket test."""

from datetime import datetime, timezone
from uuid import UUID

from academy_learning.api import Principal
from tests.support import fixture_app, new_test_engine


CLOCK = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
MEMBER = Principal(UUID(int=501), UUID(int=502), UUID(int=510))
OTHER = Principal(MEMBER.org_id, MEMBER.site_id, UUID(int=511))
GUEST = Principal(MEMBER.org_id, MEMBER.site_id, UUID(int=512))


def create_app():
    return fixture_app(new_test_engine(), {"wire-member": MEMBER, "wire-other": OTHER, "wire-guest": GUEST}, CLOCK)
