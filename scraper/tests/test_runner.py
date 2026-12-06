import uuid
from unittest.mock import AsyncMock, MagicMock

import httpx

from core.extractor import AIJobExtractor
from core.http import JobClosedError, JobSkippedByUser, PauseAction, RateLimitSafeClient
from core.models import CompanySeed, JobStub, RawJobDetail
from core.runner import BaseSiteScraper, ScraperRunner
from sites.ibm import IBMCareersScraper


class DummySite(BaseSiteScraper):
    source_name = "careers.dummy.com"
    company = CompanySeed(name="Dummy Corp")

    def __init__(self, stubs: list[JobStub], fail_on_id: str | None = None) -> None:
        self._stubs = stubs
        self._fail_on_id = fail_on_id

    async def fetch_listings(self, http: RateLimitSafeClient) -> list[JobStub]:
        return self._stubs

    async def fetch_job_detail(self, http: RateLimitSafeClient, stub: JobStub) -> RawJobDetail:
        if stub.source_job_id == self._fail_on_id:
            await http.request("GET", stub.url)
        return RawJobDetail(
            source_job_id=stub.source_job_id,
            url=stub.url,
            raw_text="Remote Python developer role.",
            title_hint=stub.title_hint or "Backend Engineer",
            location_hint="Bengaluru, Karnataka, India",
        )


async def test_runner_skips_existing_and_runs_cleanup() -> None:
    company_id = uuid.uuid4()
    api = MagicMock()
    api.get_or_create_company = AsyncMock(return_value=company_id)
    api.get_active_job_ids = AsyncMock(return_value={"job-1"})
    api.get_or_create_location = AsyncMock(return_value=uuid.uuid4())
    api.upsert_job = AsyncMock(return_value={})
    api.cleanup_jobs = AsyncMock(return_value=1)

    http = MagicMock(spec=RateLimitSafeClient)
    http.polite_sleep = AsyncMock()

    embedder = MagicMock()
    embedder.embed.return_value = [0.1] * 768

    extractor = AIJobExtractor(api_url="", api_key="", model="")
    runner = ScraperRunner(api=api, http=http, extractor=extractor, embedder=embedder)

    stubs = [
        JobStub(source_job_id="job-1", url="https://example.com/1"),
        JobStub(source_job_id="job-2", url="https://example.com/2"),
    ]
    stats = await runner.run(DummySite(stubs))

    assert stats.total_listed == 2
    assert stats.skipped_existing == 1
    assert stats.processed_new == 1
    assert stats.deactivated == 1
    assert api.upsert_job.await_count == 1
    assert api.upsert_job.call_args.args[0]["source_job_id"] == "job-2"
    assert api.upsert_job.call_args.args[0]["details_fetched"] is True
    api.cleanup_jobs.assert_awaited_once_with("careers.dummy.com", company_id, ["job-1", "job-2"])


async def test_rate_limit_pauses_and_resumes_on_proceed() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls <= 2:
            return httpx.Response(429, text="Too Many Requests")
        return httpx.Response(200, text="OK")

    paused_messages: list[str] = []

    def fake_pause(msg: str) -> PauseAction:
        paused_messages.append(msg)
        return PauseAction.PROCEED  # user clicked Proceed

    client = RateLimitSafeClient(
        delay_min=0.0,
        delay_max=0.0,
        max_auto_retries=1,
        backoff_base_seconds=0.0,
        on_pause=fake_pause,
    )
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async with client:
        resp = await client.request("GET", "https://example.com/job")
        assert resp.status_code == 200
        assert len(paused_messages) == 1
        assert calls == 3


async def test_runner_handles_closed_and_user_skipped_jobs() -> None:
    company_id = uuid.uuid4()
    api = MagicMock()
    api.get_or_create_company = AsyncMock(return_value=company_id)
    api.get_active_job_ids = AsyncMock(return_value=set())
    api.get_or_create_location = AsyncMock(return_value=uuid.uuid4())
    api.upsert_job = AsyncMock(return_value={})
    api.cleanup_jobs = AsyncMock(return_value=0)

    http = MagicMock(spec=RateLimitSafeClient)
    http.polite_sleep = AsyncMock()
    embedder = MagicMock()
    embedder.embed.return_value = [0.1] * 768
    extractor = AIJobExtractor(api_url="", api_key="", model="")

    class MixedSite(BaseSiteScraper):
        source_name = "careers.ibm.com"
        company = CompanySeed(name="IBM")

        async def fetch_listings(self, http):
            return [
                JobStub(source_job_id="closed-1", url="https://ibm.com/1"),
                JobStub(source_job_id="skip-2", url="https://ibm.com/2"),
                JobStub(source_job_id="ok-3", url="https://ibm.com/3"),
            ]

        async def fetch_job_detail(self, http, stub):
            if stub.source_job_id == "closed-1":
                raise JobClosedError("redirected to closedjob")
            if stub.source_job_id == "skip-2":
                raise JobSkippedByUser("skipped by user")
            return RawJobDetail(
                source_job_id=stub.source_job_id,
                url=stub.url,
                raw_text="Remote Python Engineer role.",
                title_hint="Python Engineer",
            )

    runner = ScraperRunner(api=api, http=http, extractor=extractor, embedder=embedder)
    stats = await runner.run(MixedSite())

    assert stats.skipped_closed == 1
    assert stats.skipped_by_user == 1
    assert stats.processed_new == 1
    assert stats.stopped_early is False
    assert api.upsert_job.await_count == 1
    assert api.upsert_job.call_args.args[0]["source_job_id"] == "ok-3"


def test_ibm_parse_detail_html_extracts_sidebar_and_strips_boilerplate() -> None:
    html = """
    <html><body>
      <aside class="aside">
        <div class="article__content__view__field">
          <div class="article__content__view__field__label">City</div>
          <div class="article__content__view__field__value">Bangalore</div>
        </div>
        <div class="article__content__view__field">
          <div class="article__content__view__field__label">State/Province</div>
          <div class="article__content__view__field__value">Karnataka</div>
        </div>
        <div class="article__content__view__field">
          <div class="article__content__view__field__label">Country</div>
          <div class="article__content__view__field__value">India</div>
        </div>
        <div class="article__content__view__field">
          <div class="article__content__view__field__label">Work arrangement</div>
          <div class="article__content__view__field__value">Hybrid</div>
        </div>
        <div class="article__content__view__field">
          <div class="article__content__view__field__label">Area of work</div>
          <div class="article__content__view__field__value">Software Engineering</div>
        </div>
        <div class="article__content__view__field">
          <div class="article__content__view__field__label">Employment type</div>
          <div class="article__content__view__field__value">Regular</div>
        </div>
      </aside>
      <div id="jobDetailWidget">
        <p>Build scalable AI systems. Years of Experience: 3 - 5</p>
        <details class="article article--details article--collapsible article--open">
          <summary>ABOUT BUSINESS UNIT</summary>
          <p>Boilerplate text that should be excluded.</p>
        </details>
      </div>
    </body></html>
    """
    stub = JobStub(
        source_job_id="139479",
        url="https://careers.ibm.com/en_US/careers/JobDetail?jobId=139479",
        title_hint="Applied AI Specialist",
        metadata={"dcdate": "2026-12-03"},
    )
    detail = IBMCareersScraper.parse_detail_html(stub, html)
    assert detail.city_hint == "Bangalore"
    assert detail.state_hint == "Karnataka"
    assert detail.country_hint == "India"
    assert detail.work_mode_hint == "Hybrid"
    assert detail.department_hint == "Software Engineering"
    assert detail.employment_type_hint == "Regular"
    assert "Build scalable AI systems." in detail.raw_text
    assert "ABOUT BUSINESS UNIT" not in detail.raw_text
    assert IBMCareersScraper.extract_job_id(stub.url, "fallback") == "139479"
    assert IBMCareersScraper.extract_city("Kolkata, IN") == "Kolkata"


def test_extracted_job_data_normalizes_enum_synonyms_and_unknown() -> None:
    from core.models import EmploymentType, ExtractedJobData, SeniorityLevel, WorkMode

    job = ExtractedJobData.model_validate(
        {
            "title": "Engineer",
            "description": "Desc",
            "employment_type": "FIXED_TERM",
            "seniority_level": "PROFESSIONAL",
            "work_mode": "ON-SITE",
        }
    )
    assert job.employment_type == EmploymentType.CONTRACT
    assert job.seniority_level == SeniorityLevel.MID_LEVEL
    assert job.work_mode == WorkMode.ONSITE

    fallback = ExtractedJobData.model_validate(
        {
            "title": "Engineer",
            "description": "Desc",
            "employment_type": "WEIRD_VALUE",
            "seniority_level": "SOMETHING_ELSE",
            "work_mode": "MARS",
        }
    )
    assert fallback.employment_type == EmploymentType.UNKNOWN
    assert fallback.seniority_level == SeniorityLevel.UNKNOWN
    assert fallback.work_mode == WorkMode.UNKNOWN


def test_listing_cache_save_and_load(tmp_path) -> None:
    from core.cache import ListingCache

    cache = ListingCache(cache_dir=tmp_path, ttl_hours=12.0)
    stubs = [JobStub(source_job_id="101", url="https://example.com/101")]
    cache.save("careers.ibm.com", stubs)

    loaded = cache.load("careers.ibm.com")
    assert loaded is not None
    assert len(loaded) == 1
    assert loaded[0].source_job_id == "101"


def test_refine_extracted_data_fixes_experience_seniority_and_description() -> None:
    from datetime import datetime, timezone

    from core.extractor import refine_extracted_data
    from core.models import ExtractedJobData, SeniorityLevel

    posted = datetime(2026, 12, 3, tzinfo=timezone.utc)
    raw = RawJobDetail(
        source_job_id="999",
        url="https://careers.ibm.com/job/999",
        raw_text="Full real description.\nYears of Experience:18 - 20",
        title_hint="Cloud Solutions Architect",
        posted_at_hint=posted,
    )
    llm_out = ExtractedJobData(
        title="Cloud Solutions Architect",
        description="Placeholder",
        experience_min=18,
        experience_max=20,
        posted_at=None,
        seniority_level=SeniorityLevel.MID_LEVEL,
    )

    refined = refine_extracted_data(llm_out, raw)
    assert refined.description == raw.raw_text
    assert refined.experience_min == 18
    assert refined.experience_max == 20
    assert refined.posted_at == posted
    assert refined.seniority_level == SeniorityLevel.LEAD
