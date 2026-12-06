import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LocationBase(BaseModel):
    country: str | None = None
    state: str | None = None
    city: str | None = None


class LocationCreate(LocationBase):
    pass


class LocationUpdate(LocationBase):
    pass


class LocationRead(LocationBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
