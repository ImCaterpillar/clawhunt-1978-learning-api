"""Wire contracts shared by the FastAPI routes and the OpenAPI document."""

from uuid import UUID

from pydantic import AwareDatetime, BaseModel


class UpcomingCourse(BaseModel):
    course: str
    period: str
    starts_at: AwareDatetime
    location_name: str
    status: str
    can_cancel: bool
    event_id: UUID


class HistoryItem(BaseModel):
    course: str
    category: str
    checked_in_at: AwareDatetime | None
    completed: bool
    hours: float
    evaluated: bool
    can_evaluate: bool


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    next_cursor: str | None


class Summary(BaseModel):
    completed_count: int
    total_hours: float
    quota: int | None = None
    remaining: int | None = None


class LearningResponse(BaseModel):
    upcoming: list[UpcomingCourse]
    history: HistoryPage | None = None
    summary: Summary | None = None


class ApplicationItem(BaseModel):
    id: UUID
    camp: str
    status: str
    applied_at: AwareDatetime


class ApplicationsResponse(BaseModel):
    items: list[ApplicationItem]
