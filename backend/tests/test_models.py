import uuid

from fastapi.testclient import TestClient

from app.db.base import Base
from app.main import app
from app.models import CompanySize, EmploymentType, SeniorityLevel, WorkMode
from app.schemas import CompanyCreate, JobCreate, LocationCreate


def test_health_endpoint() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_metadata_tables_registered() -> None:
    assert {
        "companies",
        "locations",
        "jobs",
        "users",
        "saved_searches",
        "user_job_states",
        "user_profiles",
        "job_alerts",
        "alert_delivery_logs",
        "scraper_configs",
        "scraper_runs",
        "worker_heartbeats",
    }.issubset(
        set(Base.metadata.tables.keys())
    )


def test_schemas_and_enums_validate() -> None:
    company = CompanyCreate(name="Acme Corp", company_size=CompanySize.SIZE_51_200)
    location = LocationCreate(country="India", state="Karnataka", city="Bengaluru")
    job = JobCreate(
        source_job_id="acme-123",
        url="https://careers.acme.com/jobs/123",
        title="Backend Engineer",
        description="Build Python and FastAPI services.",
        employment_type=EmploymentType.FULL_TIME,
        seniority_level=SeniorityLevel.MID_LEVEL,
        work_mode=WorkMode.HYBRID,
        company_id=uuid.uuid4(),
        source="careers.acme.com",
    )
    assert company.company_size == CompanySize.SIZE_51_200
    assert location.city == "Bengaluru"
    assert job.work_mode == WorkMode.HYBRID
