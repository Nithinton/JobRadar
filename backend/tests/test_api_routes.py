import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app


def test_openapi_registers_all_crud_routes() -> None:
    client = TestClient(app)
    paths = client.get("/openapi.json").json()["paths"]

    expected_paths = {
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/token",
        "/api/v1/auth/refresh",
        "/api/v1/auth/me",
        "/api/v1/companies/",
        "/api/v1/companies/{company_id}",
        "/api/v1/locations/",
        "/api/v1/locations/{location_id}",
        "/api/v1/jobs/",
        "/api/v1/jobs/filter",
        "/api/v1/jobs/search",
        "/api/v1/jobs/upsert",
        "/api/v1/jobs/active-ids",
        "/api/v1/jobs/cleanup",
        "/api/v1/jobs/{job_id}",
        "/api/v1/saved-searches/",
        "/api/v1/saved-searches/{view_id}",
        "/api/v1/saved-searches/{view_id}/results",
        "/api/v1/job-states/",
        "/api/v1/job-states/ids",
        "/api/v1/job-states/{job_id}",
        "/api/v1/profile/",
        "/api/v1/profile/parse-resume",
        "/api/v1/alerts/",
        "/api/v1/alerts/logs",
        "/api/v1/alerts/{alert_id}",
        "/api/v1/alerts/{alert_id}/preview",
        "/api/v1/admin/overview",
        "/api/v1/admin/scrapers/{site_key}",
        "/api/v1/admin/scrapers/{site_key}/trigger",
        "/api/v1/admin/runs/{run_id}/stop",
        "/api/v1/admin/maintenance/fix-locations",
    }
    assert expected_paths.issubset(set(paths.keys()))


def test_cleanup_rejects_empty_active_ids() -> None:
    fake_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/jobs/cleanup",
            json={"source": "careers.acme.com", "active_source_job_ids": []},
        )
        assert res.status_code == 400
        assert "safety guard" in res.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_get_missing_job_returns_404() -> None:
    fake_db = AsyncMock()
    fake_db.get.return_value = None
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)
        res = client.get(f"/api/v1/jobs/{uuid.uuid4()}")
        assert res.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_create_company_endpoint() -> None:
    now = datetime.now(timezone.utc)
    fake_db = MagicMock()
    fake_db.commit = AsyncMock()

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = now
        obj.updated_at = now

    fake_db.refresh = AsyncMock(side_effect=fake_refresh)
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/companies/",
            json={"name": "Acme Corp", "company_size": "51-200"},
        )
        assert res.status_code == 201
        body = res.json()
        assert body["name"] == "Acme Corp"
        assert body["company_size"] == "51-200"
        assert "id" in body
    finally:
        app.dependency_overrides.clear()


def test_semantic_search_requires_query_or_embedding() -> None:
    fake_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)
        res = client.post("/api/v1/jobs/search", json={})
        assert res.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_semantic_search_returns_ranked_results(monkeypatch) -> None:
    now = datetime.now(timezone.utc)
    fake_job = MagicMock()
    fake_job.id = uuid.uuid4()
    fake_job.source_job_id = "147671"
    fake_job.url = "https://careers.ibm.com/careers/JobDetail?jobId=147671"
    fake_job.title = "Applied AI Engineer"
    fake_job.description = "Build FastAPI and LLM systems."
    fake_job.employment_type = None
    fake_job.experience_min = 3
    fake_job.experience_max = 5
    fake_job.posted_at = now
    fake_job.seniority_level = None
    fake_job.department = "Software Engineering"
    fake_job.work_mode = "HYBRID"
    fake_job.company_id = uuid.uuid4()
    fake_job.location_id = None
    fake_job.location = None
    fake_job.source = "careers.ibm.com"
    fake_job.is_active = True
    fake_job.details_fetched = True
    fake_job.first_seen_at = now
    fake_job.last_seen_at = now
    fake_job.created_at = now
    fake_job.updated_at = now

    fake_result = MagicMock()
    fake_result.all.return_value = [(fake_job, 0.87654)]
    fake_db = AsyncMock()
    fake_db.execute.return_value = fake_result

    monkeypatch.setattr("app.api.v1.jobs.embed_query", lambda text: [0.1] * 768)
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/jobs/search",
            json={
                "query": "Python FastAPI LLM engineer",
                "work_modes": ["HYBRID", "REMOTE"],
                "seniority_levels": ["MID_LEVEL", "SENIOR"],
                "limit": 10,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert len(body) == 1
        assert body[0]["similarity"] == 0.8765
        assert body[0]["job"]["title"] == "Applied AI Engineer"
    finally:
        app.dependency_overrides.clear()


def test_filter_endpoint_accepts_same_multi_value_payload() -> None:
    fake_result = MagicMock()
    fake_result.scalars.return_value.all.return_value = []
    fake_db = AsyncMock()
    fake_db.execute.return_value = fake_result
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/jobs/filter",
            json={
                "query": "Python",
                "work_modes": ["HYBRID", "REMOTE"],
                "location_ids": [str(uuid.uuid4()), str(uuid.uuid4())],
                "limit": 10,
            },
        )
        assert res.status_code == 200
        assert res.json() == []
    finally:
        app.dependency_overrides.clear()


def test_jwt_and_password_hash_roundtrip_and_auth_me() -> None:
    from app.core.security import create_access_token, hash_password, verify_password

    hashed = hash_password("SuperSecret123!")
    assert verify_password("SuperSecret123!", hashed)
    assert not verify_password("wrong", hashed)

    now = datetime.now(timezone.utc)
    user_id = uuid.uuid4()
    fake_user = MagicMock()
    fake_user.id = user_id
    fake_user.username = "nithin"
    fake_user.email = "nithin@example.com"
    fake_user.is_active = True
    fake_user.is_superuser = False
    fake_user.created_at = now
    fake_user.updated_at = now

    fake_db = AsyncMock()
    fake_db.get.return_value = fake_user
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        token = create_access_token(user_id)
        client = TestClient(app)
        res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        assert res.json()["username"] == "nithin"
        assert res.json()["email"] == "nithin@example.com"
    finally:
        app.dependency_overrides.clear()


def test_saved_searches_requires_auth() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/saved-searches/")
    assert res.status_code == 401


def test_create_and_run_saved_search_view(monkeypatch) -> None:
    from app.core.security import get_current_user

    now = datetime.now(timezone.utc)
    user_id = uuid.uuid4()
    fake_user = MagicMock(id=user_id, is_active=True)

    fake_db = MagicMock()
    fake_db.commit = AsyncMock()

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = now
        obj.updated_at = now

    fake_db.refresh = AsyncMock(side_effect=fake_refresh)
    monkeypatch.setattr("app.api.v1.saved_searches.embed_query", lambda text: [0.2] * 768)

    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/saved-searches/",
            json={
                "name": "Remote AI Python",
                "is_semantic": True,
                "min_similarity": 0.4,
                "filters": {
                    "query": "Python FastAPI AI engineer",
                    "work_modes": ["REMOTE", "HYBRID"],
                },
            },
        )
        assert res.status_code == 201
        body = res.json()
        assert body["name"] == "Remote AI Python"
        assert body["is_semantic"] is True
        assert body["filters"]["work_modes"] == ["REMOTE", "HYBRID"]
    finally:
        app.dependency_overrides.clear()


def test_job_states_requires_auth() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/job-states/ids")
    assert res.status_code == 401


def test_upsert_user_job_state() -> None:
    from app.core.security import get_current_user

    now = datetime.now(timezone.utc)
    user_id = uuid.uuid4()
    job_id = uuid.uuid4()
    fake_user = MagicMock(id=user_id, is_active=True)

    fake_execute_result = MagicMock()
    fake_execute_result.scalar_one_or_none.return_value = None

    fake_db = MagicMock()
    fake_db.get = AsyncMock(return_value=MagicMock(id=job_id))
    fake_db.execute = AsyncMock(return_value=fake_execute_result)
    fake_db.commit = AsyncMock()

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = now
        obj.updated_at = now

    fake_db.refresh = AsyncMock(side_effect=fake_refresh)

    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        res = client.put(
            f"/api/v1/job-states/{job_id}",
            json={"is_saved": True, "is_applied": False},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["is_saved"] is True
        assert body["is_applied"] is False
        assert body["is_hidden"] is False
    finally:
        app.dependency_overrides.clear()


def test_upsert_user_profile(monkeypatch) -> None:
    from app.core.security import get_current_user

    now = datetime.now(timezone.utc)
    user_id = uuid.uuid4()
    fake_user = MagicMock(id=user_id, is_active=True)

    fake_execute_result = MagicMock()
    fake_execute_result.scalar_one_or_none.return_value = None

    fake_db = MagicMock()
    fake_db.execute = AsyncMock(return_value=fake_execute_result)
    fake_db.commit = AsyncMock()

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = now
        obj.updated_at = now

    fake_db.refresh = AsyncMock(side_effect=fake_refresh)
    monkeypatch.setattr("app.api.v1.profile.embed_query", lambda text: [0.3] * 768)

    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        res = client.put(
            "/api/v1/profile/",
            json={
                "target_roles": ["Backend Engineer"],
                "skills": ["Python", "FastAPI"],
                "experience_years": 4,
                "preferred_work_modes": ["REMOTE", "HYBRID"],
                "preferred_location_ids": [],
                "summary": "Building scalable Python APIs.",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["target_roles"] == ["Backend Engineer"]
        assert body["skills"] == ["Python", "FastAPI"]
        assert body["onboarding_completed"] is True
    finally:
        app.dependency_overrides.clear()


def test_upsert_scheduled_digest_alert() -> None:
    from app.core.security import get_current_user

    now = datetime.now(timezone.utc)
    user_id = uuid.uuid4()
    view_id = uuid.uuid4()
    fake_user = MagicMock(id=user_id, is_active=True)

    fake_view = MagicMock(id=view_id, user_id=user_id)
    view_result = MagicMock()
    view_result.scalar_one_or_none.return_value = fake_view

    existing_alert_result = MagicMock()
    existing_alert_result.scalar_one_or_none.return_value = None

    fake_db = MagicMock()
    fake_db.execute = AsyncMock(side_effect=[view_result, existing_alert_result])
    fake_db.commit = AsyncMock()

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.last_sent_at = None
        obj.created_at = now
        obj.updated_at = now

    fake_db.refresh = AsyncMock(side_effect=fake_refresh)

    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        res = client.put(
            "/api/v1/alerts/",
            json={
                "saved_search_id": str(view_id),
                "days_of_week": ["MON", "WED", "FRI"],
                "preferred_time": "09:00",
                "timezone": "Asia/Kolkata",
                "max_jobs": 5,
                "is_active": True,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["days_of_week"] == ["MON", "WED", "FRI"]
        assert body["preferred_time"] == "09:00"
        assert body["max_jobs"] == 5
        assert body["is_active"] is True
    finally:
        app.dependency_overrides.clear()


async def test_digest_ai_filter_and_unapplied_exclusion(monkeypatch) -> None:
    from app.services.digest_sender import filter_relevant_jobs_with_ai, select_digest_jobs

    job1_id = uuid.uuid4()
    job2_id = uuid.uuid4()
    job1 = MagicMock(
        id=job1_id,
        title="Backend Python Engineer",
        work_mode=MagicMock(value="REMOTE"),
        seniority_level=MagicMock(value="MID_LEVEL"),
        experience_min=3,
        experience_max=5,
        department="Engineering",
        description="Python FastAPI PostgreSQL",
    )
    job2 = MagicMock(
        id=job2_id,
        title="Principal COBOL Architect",
        work_mode=MagicMock(value="ONSITE"),
        seniority_level=MagicMock(value="EXECUTIVE"),
        experience_min=15,
        experience_max=20,
        department="Legacy",
        description="Mainframe COBOL",
    )
    profile = MagicMock(
        onboarding_completed=True,
        target_roles=["Backend Engineer"],
        skills=["Python", "FastAPI"],
        experience_years=4,
        preferred_work_modes=[],
        summary="Python backend developer",
        profile_embedding=None,
    )
    saved_search = MagicMock(is_semantic=False, filters={}, embedding=None)
    saved_search.name = "Python Remote"

    fake_resp = MagicMock()
    fake_resp.raise_for_status = MagicMock()
    fake_resp.json.return_value = {"message": {"content": f'{{"relevant_job_ids": ["{job1_id}"]}}'}}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return fake_resp

    monkeypatch.setattr("app.services.digest_sender.httpx.AsyncClient", FakeAsyncClient)

    filtered = await filter_relevant_jobs_with_ai([job1, job2], profile, saved_search, max_jobs=5)
    assert [j.id for j in filtered] == [job1_id]

    executed_stmts = []
    count_result = MagicMock()
    count_result.scalar_one.return_value = 1
    list_result = MagicMock()
    list_result.scalars.return_value.all.return_value = [job1]

    fake_db = MagicMock()

    async def fake_execute(stmt):
        executed_stmts.append(str(stmt))
        return count_result if len(executed_stmts) == 1 else list_result

    fake_db.execute = fake_execute
    alert = MagicMock(id=uuid.uuid4(), user_id=uuid.uuid4(), max_jobs=5)

    selected, total = await select_digest_jobs(fake_db, alert, saved_search, profile)
    assert [j.id for j in selected] == [job1_id]
    assert total >= 1
    assert "is_applied" in executed_stmts[0] and "is_hidden" in executed_stmts[0]


def test_admin_overview_rejects_non_superuser() -> None:
    from app.core.security import get_current_user

    fake_user = MagicMock(id=uuid.uuid4(), is_active=True, is_superuser=False)
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        res = client.get("/api/v1/admin/overview")
        assert res.status_code == 403
    finally:
        app.dependency_overrides.clear()
