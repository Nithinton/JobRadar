import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EmploymentType, SeniorityLevel, WorkMode
from app.schemas.location import LocationRead


class JobBase(BaseModel):
    source_job_id: str
    url: str
    title: str
    description: str
    employment_type: EmploymentType | None = None
    experience_min: int | None = Field(default=None, ge=0)
    experience_max: int | None = Field(default=None, ge=0)
    posted_at: datetime | None = None
    seniority_level: SeniorityLevel | None = None
    department: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN
    company_id: uuid.UUID
    location_id: uuid.UUID | None = None
    source: str
    is_active: bool = True
    details_fetched: bool = False


class JobCreate(JobBase):
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    embedding: list[float] | None = None


class JobUpdate(BaseModel):
    url: str | None = None
    title: str | None = None
    description: str | None = None
    employment_type: EmploymentType | None = None
    experience_min: int | None = Field(default=None, ge=0)
    experience_max: int | None = Field(default=None, ge=0)
    posted_at: datetime | None = None
    seniority_level: SeniorityLevel | None = None
    department: str | None = None
    work_mode: WorkMode | None = None
    location_id: uuid.UUID | None = None
    last_seen_at: datetime | None = None
    is_active: bool | None = None
    details_fetched: bool | None = None
    embedding: list[float] | None = None


class JobRead(JobBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    location: LocationRead | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    created_at: datetime
    updated_at: datetime


class JobCleanupRequest(BaseModel):
    """Mark jobs for a given source/company inactive when they are no longer listed."""

    source: str
    company_id: uuid.UUID | None = None
    active_source_job_ids: list[str]


class JobFilterParams(BaseModel):
    """Shared multi-value filter payload for both non-semantic and semantic job searches."""

    query: str | None = Field(
        default=None,
        description="Keyword search (non-semantic) or natural-language query/resume (semantic)",
    )
    company_ids: list[uuid.UUID] | None = None
    location_ids: list[uuid.UUID] | None = None
    sources: list[str] | None = None
    employment_types: list[EmploymentType] | None = None
    work_modes: list[WorkMode] | None = None
    seniority_levels: list[SeniorityLevel] | None = None
    departments: list[str] | None = None
    experience_min: int | None = Field(default=None, ge=0)
    experience_max: int | None = Field(default=None, ge=0)
    is_active: bool | None = True
    details_fetched: bool | None = None
    posted_after: datetime | None = None
    posted_before: datetime | None = None
    sort_by: Literal["relevance", "newest", "oldest", "experience_asc", "experience_desc"] = "relevance"
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=200)


class JobSearchRequest(JobFilterParams):
    """Semantic search request sharing the exact same filter fields as JobFilterParams."""

    embedding: list[float] | None = Field(default=None, description="Optional pre-computed embedding vector")
    min_similarity: float = Field(default=0.0, ge=-1.0, le=1.0)


class JobSearchResult(BaseModel):
    job: JobRead
    similarity: float
