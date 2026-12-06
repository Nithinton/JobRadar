from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class EmploymentType(str, Enum):
    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    CONTRACT = "CONTRACT"
    INTERNSHIP = "INTERNSHIP"
    FREELANCE = "FREELANCE"
    TEMPORARY = "TEMPORARY"
    PERMANENT = "PERMANENT"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class WorkMode(str, Enum):
    REMOTE = "REMOTE"
    HYBRID = "HYBRID"
    ONSITE = "ONSITE"
    UNKNOWN = "UNKNOWN"


class SeniorityLevel(str, Enum):
    INTERN = "INTERN"
    ENTRY_LEVEL = "ENTRY_LEVEL"
    JUNIOR = "JUNIOR"
    MID_LEVEL = "MID_LEVEL"
    SENIOR = "SENIOR"
    LEAD = "LEAD"
    MANAGER = "MANAGER"
    DIRECTOR = "DIRECTOR"
    EXECUTIVE = "EXECUTIVE"
    UNKNOWN = "UNKNOWN"


class CompanySize(str, Enum):
    SIZE_1_10 = "1-10"
    SIZE_11_50 = "11-50"
    SIZE_51_200 = "51-200"
    SIZE_201_500 = "201-500"
    SIZE_501_1000 = "501-1000"
    SIZE_1001_5000 = "1001-5000"
    SIZE_5001_10000 = "5001-10000"
    SIZE_10000_PLUS = "10000+"


class CompanySeed(BaseModel):
    name: str
    website: str | None = None
    logo_url: str | None = None
    industry: str | None = None
    company_size: CompanySize | None = None


class JobStub(BaseModel):
    """Lightweight item returned by a site's listing page/API."""

    source_job_id: str
    url: str
    title_hint: str | None = None
    location_hint: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RawJobDetail(BaseModel):
    """Raw job details fetched from a single job page/API."""

    source_job_id: str
    url: str
    raw_text: str
    title_hint: str | None = None
    location_hint: str | None = None
    country_hint: str | None = None
    state_hint: str | None = None
    city_hint: str | None = None
    department_hint: str | None = None
    work_mode_hint: str | None = None
    employment_type_hint: str | None = None
    seniority_hint: str | None = None
    posted_at_hint: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExtractedLocation(BaseModel):
    country: str | None = None
    state: str | None = None
    city: str | None = None


class ExtractedJobData(BaseModel):
    """Structured output produced by the AI transformer matching the Unified Job Model."""

    title: str
    description: str
    employment_type: EmploymentType | None = EmploymentType.UNKNOWN
    experience_min: int | None = Field(default=None, ge=0)
    experience_max: int | None = Field(default=None, ge=0)
    posted_at: datetime | None = None
    seniority_level: SeniorityLevel | None = SeniorityLevel.UNKNOWN
    department: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN
    location: ExtractedLocation | None = None

    @field_validator("employment_type", mode="before")
    @classmethod
    def normalize_employment_type(cls, v: Any) -> EmploymentType:
        if isinstance(v, EmploymentType):
            return v
        if not v or not isinstance(v, str):
            return EmploymentType.UNKNOWN
        key = v.strip().upper().replace("-", "_").replace(" ", "_")
        aliases = {
            "REGULAR": EmploymentType.FULL_TIME,
            "FULLTIME": EmploymentType.FULL_TIME,
            "PARTTIME": EmploymentType.PART_TIME,
            "FIXED_TERM": EmploymentType.CONTRACT,
            "FIXED": EmploymentType.CONTRACT,
            "INTERN": EmploymentType.INTERNSHIP,
            "CO_OP": EmploymentType.INTERNSHIP,
        }
        if key in aliases:
            return aliases[key]
        try:
            return EmploymentType(key)
        except ValueError:
            return EmploymentType.UNKNOWN

    @field_validator("seniority_level", mode="before")
    @classmethod
    def normalize_seniority_level(cls, v: Any) -> SeniorityLevel:
        if isinstance(v, SeniorityLevel):
            return v
        if not v or not isinstance(v, str):
            return SeniorityLevel.UNKNOWN
        key = v.strip().upper().replace("-", "_").replace(" ", "_")
        aliases = {
            "INTERNSHIP": SeniorityLevel.INTERN,
            "ENTRY": SeniorityLevel.ENTRY_LEVEL,
            "GRADUATE": SeniorityLevel.ENTRY_LEVEL,
            "EARLY_PROFESSIONAL": SeniorityLevel.JUNIOR,
            "ASSOCIATE": SeniorityLevel.JUNIOR,
            "MID": SeniorityLevel.MID_LEVEL,
            "PROFESSIONAL": SeniorityLevel.MID_LEVEL,
            "EXPERIENCED": SeniorityLevel.MID_LEVEL,
            "PRINCIPAL": SeniorityLevel.LEAD,
            "STAFF": SeniorityLevel.LEAD,
            "VP": SeniorityLevel.EXECUTIVE,
        }
        if key in aliases:
            return aliases[key]
        try:
            return SeniorityLevel(key)
        except ValueError:
            return SeniorityLevel.UNKNOWN

    @field_validator("work_mode", mode="before")
    @classmethod
    def normalize_work_mode(cls, v: Any) -> WorkMode:
        if isinstance(v, WorkMode):
            return v
        if not v or not isinstance(v, str):
            return WorkMode.UNKNOWN
        key = v.strip().upper().replace("-", "_").replace(" ", "_")
        aliases = {
            "ON_SITE": WorkMode.ONSITE,
            "IN_OFFICE": WorkMode.ONSITE,
            "WORK_FROM_HOME": WorkMode.REMOTE,
            "WFH": WorkMode.REMOTE,
            "FLEXIBLE": WorkMode.HYBRID,
        }
        if key in aliases:
            return aliases[key]
        try:
            return WorkMode(key)
        except ValueError:
            return WorkMode.UNKNOWN
