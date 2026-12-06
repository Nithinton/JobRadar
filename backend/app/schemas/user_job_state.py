import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.job import JobRead


class UserJobStateUpsert(BaseModel):
    is_saved: bool | None = None
    is_applied: bool | None = None
    is_hidden: bool | None = None


class UserJobStateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID
    is_saved: bool
    is_applied: bool
    is_hidden: bool
    created_at: datetime
    updated_at: datetime


class UserJobStateWithJob(BaseModel):
    state: UserJobStateRead
    job: JobRead


class UserJobStateIds(BaseModel):
    saved_ids: list[uuid.UUID]
    applied_ids: list[uuid.UUID]
    hidden_ids: list[uuid.UUID]
