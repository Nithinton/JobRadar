import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.job import JobFilterParams, JobRead


class SavedSearchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    is_semantic: bool = True
    filters: JobFilterParams = Field(default_factory=JobFilterParams)
    min_similarity: float = Field(default=0.0, ge=-1.0, le=1.0)


class SavedSearchUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    is_semantic: bool | None = None
    filters: JobFilterParams | None = None
    min_similarity: float | None = Field(default=None, ge=-1.0, le=1.0)


class SavedSearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    is_semantic: bool
    filters: JobFilterParams
    min_similarity: float
    created_at: datetime
    updated_at: datetime


class SavedSearchJobItem(BaseModel):
    job: JobRead
    similarity: float | None = None


class SavedSearchResultsResponse(BaseModel):
    saved_search: SavedSearchRead
    results: list[SavedSearchJobItem]
