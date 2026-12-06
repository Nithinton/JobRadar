import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import DayOfWeek
from app.schemas.job import JobRead

_WEEKDAY_ORDER = [
    DayOfWeek.MON,
    DayOfWeek.TUE,
    DayOfWeek.WED,
    DayOfWeek.THU,
    DayOfWeek.FRI,
    DayOfWeek.SAT,
    DayOfWeek.SUN,
]


class JobAlertUpsert(BaseModel):
    saved_search_id: uuid.UUID
    days_of_week: list[DayOfWeek] = Field(
        default_factory=lambda: list(_WEEKDAY_ORDER),
        min_length=1,
        max_length=7,
    )
    preferred_time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    max_jobs: int = Field(default=5, ge=3, le=6)
    is_active: bool = True

    @model_validator(mode="after")
    def normalize_days(self) -> "JobAlertUpsert":
        selected = set(self.days_of_week)
        self.days_of_week = [d for d in _WEEKDAY_ORDER if d in selected]
        return self


class JobAlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    saved_search_id: uuid.UUID
    days_of_week: list[DayOfWeek]
    preferred_time: str
    timezone: str
    max_jobs: int
    is_active: bool
    last_sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DigestPreviewResponse(BaseModel):
    alert: JobAlertRead
    jobs: list[JobRead]
    total_new_matches: int
    show_more_url: str


class AlertDeliveryLogItem(BaseModel):
    id: uuid.UUID
    alert_id: uuid.UUID
    saved_search_id: uuid.UUID
    saved_search_name: str
    job_id: uuid.UUID
    job_title: str
    job_url: str
    work_mode: str
    sent_at: datetime


class DigestSendNowResponse(BaseModel):
    sent_jobs: int
    dry_run: bool
    message: str
    jobs: list[JobRead]
