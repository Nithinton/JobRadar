import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import CompanySize


class CompanyBase(BaseModel):
    name: str
    website: str | None = None
    logo_url: str | None = None
    industry: str | None = None
    company_size: CompanySize | None = None


class CompanyCreate(CompanyBase):
    pass


class CompanyUpdate(BaseModel):
    name: str | None = None
    website: str | None = None
    logo_url: str | None = None
    industry: str | None = None
    company_size: CompanySize | None = None


class CompanyRead(CompanyBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
