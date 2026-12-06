import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ScraperConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    site_key: str
    display_name: str
    is_enabled: bool
    interval_hours: int
    query: str
    max_pages: int | None
    trigger_requested: bool
    last_run_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ScraperConfigUpdate(BaseModel):
    is_enabled: bool | None = None
    interval_hours: int | None = Field(default=None, ge=1, le=168)
    query: str | None = Field(default=None, max_length=255)
    max_pages: int | None = Field(default=None, ge=1, le=500)


class ScraperRunCreate(BaseModel):
    site_key: str = Field(min_length=1, max_length=64)
    source_name: str = Field(min_length=1, max_length=128)
    triggered_by: str = Field(default="cli", max_length=32)


class ScraperRunUpdate(BaseModel):
    status: str | None = Field(default=None, max_length=32)
    total_listed: int | None = None
    pending_count: int | None = None
    skipped_existing: int | None = None
    processed_new: int | None = None
    skipped_closed: int | None = None
    skipped_by_user: int | None = None
    failed_count: int | None = None
    deactivated_count: int | None = None
    eta_seconds: int | None = None
    error_message: str | None = None
    error_logs: list[dict[str, Any]] | None = None
    finished: bool = False


class ScraperRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    site_key: str
    source_name: str
    status: str
    triggered_by: str
    total_listed: int
    pending_count: int
    skipped_existing: int
    processed_new: int
    skipped_closed: int
    skipped_by_user: int
    failed_count: int
    deactivated_count: int
    eta_seconds: int | None
    stop_requested: bool
    error_message: str | None
    error_logs: list[dict[str, Any]]
    started_at: datetime
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WorkerHeartbeatIn(BaseModel):
    worker_name: str = Field(min_length=1, max_length=64)
    status: str = Field(default="ONLINE", max_length=32)
    current_task: str | None = Field(default=None, max_length=255)
    last_error: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class WorkerHeartbeatRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    worker_name: str
    status: str
    current_task: str | None
    last_error: str | None
    meta: dict[str, Any]
    last_heartbeat_at: datetime
    updated_at: datetime


class AdminStatsRead(BaseModel):
    total_jobs: int
    active_jobs: int
    total_companies: int
    total_users: int
    active_alerts: int
    partial_locations: int
    smtp_configured: bool = False


class AdminAlertSummary(BaseModel):
    id: uuid.UUID
    user_email: str
    username: str
    saved_search_id: uuid.UUID
    saved_search_name: str
    days_of_week: list[str]
    preferred_time: str
    timezone: str
    max_jobs: int
    is_active: bool
    last_sent_at: datetime | None
    total_sent_jobs: int


class AdminOverviewResponse(BaseModel):
    stats: AdminStatsRead
    workers: list[WorkerHeartbeatRead]
    scrapers: list[ScraperConfigRead]
    recent_runs: list[ScraperRunRead]
    alerts: list[AdminAlertSummary] = Field(default_factory=list)


class BatchTriggerRequest(BaseModel):
    site_keys: list[str] = Field(min_length=1)
