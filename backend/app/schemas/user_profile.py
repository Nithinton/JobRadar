import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import WorkMode


class UserProfileUpsert(BaseModel):
    target_roles: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    experience_years: int | None = Field(default=None, ge=0, le=60)
    preferred_work_modes: list[WorkMode] = Field(default_factory=list)
    preferred_location_ids: list[uuid.UUID] = Field(default_factory=list)
    summary: str | None = Field(default=None, max_length=4000)


class UserProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    target_roles: list[str]
    skills: list[str]
    experience_years: int | None
    preferred_work_modes: list[WorkMode]
    preferred_location_ids: list[uuid.UUID]
    summary: str | None
    onboarding_completed: bool
    created_at: datetime
    updated_at: datetime


class ResumeParseRequest(BaseModel):
    resume_text: str = Field(..., min_length=20, max_length=20000)


class ResumeParseResponse(BaseModel):
    target_roles: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    experience_years: int | None = Field(default=None, ge=0, le=60)
    preferred_work_modes: list[WorkMode] = Field(default_factory=list)
    summary: str | None = None
