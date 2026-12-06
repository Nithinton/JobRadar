import asyncio
import inspect
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone

from core.api_client import JobRadarAPIClient
from core.cache import ListingCache
from core.embedder import LocalEmbedder
from core.extractor import AIJobExtractor
from core.http import JobClosedError, JobSkippedByUser, RateLimitSafeClient, ScraperStoppedByUser
from core.models import CompanySeed, JobStub, RawJobDetail

logger = logging.getLogger(__name__)


class BaseSiteScraper(ABC):
    """Site-specific adapter interface. Only implement listing + detail extraction."""

    source_name: str
    company: CompanySeed

    @abstractmethod
    async def fetch_listings(self, http: RateLimitSafeClient) -> list[JobStub]:
        """Step 1: Return all currently active job stubs for this career site."""

    @abstractmethod
    async def fetch_job_detail(self, http: RateLimitSafeClient, stub: JobStub) -> RawJobDetail:
        """Step 2: Fetch and parse the raw text/metadata for a single job posting."""

    async def close(self) -> None:
        """Optional cleanup hook (e.g., closing a Playwright browser)."""
        return None


@dataclass
class SyncStats:
    total_listed: int = 0
    skipped_existing: int = 0
    processed_new: int = 0
    skipped_closed: int = 0
    skipped_by_user: int = 0
    failed: int = 0
    deactivated: int = 0
    stopped_early: bool = False


class ScraperRunner:
    """Shared resumable sync engine used by every career site scraper."""

    def __init__(
        self,
        api: JobRadarAPIClient,
        http: RateLimitSafeClient,
        extractor: AIJobExtractor,
        embedder: LocalEmbedder,
        listing_cache: ListingCache | None = None,
    ) -> None:
        self.api = api
        self.http = http
        self.extractor = extractor
        self.embedder = embedder
        self.listing_cache = listing_cache

    async def run(
        self,
        site: BaseSiteScraper,
        limit: int | None = None,
        refresh_listings: bool = False,
        site_key: str | None = None,
        triggered_by: str = "cli",
    ) -> SyncStats:
        stats = SyncStats()
        run_id: str | None = None
        can_report_start = inspect.iscoroutinefunction(getattr(self.api, "start_scraper_run", None))
        can_report_update = inspect.iscoroutinefunction(getattr(self.api, "update_scraper_run", None))
        if can_report_start:
            run_id = await self.api.start_scraper_run(
                site_key or site.source_name, site.source_name, triggered_by=triggered_by
            )
        error_logs: list[dict] = []

        def _record_error(job_id: str, exc: Exception) -> None:
            if len(error_logs) < 25:
                error_logs.append(
                    {
                        "job_id": job_id,
                        "error": f"{type(exc).__name__}: {exc}"[:500],
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )

        try:
            # 1. Ensure company exists in DB
            company_id = await self.api.get_or_create_company(site.company)

            # 2. Load from 12h cache if available, otherwise fetch current listing stubs
            stubs = None
            if self.listing_cache and not refresh_listings:
                stubs = self.listing_cache.load(site.source_name)

            if stubs is None:
                logger.info("[%s] Fetching job listings...", site.source_name)
                stubs = await site.fetch_listings(self.http)
                if stubs and self.listing_cache:
                    self.listing_cache.save(site.source_name, stubs)

            if not stubs:
                logger.warning("[%s] Listing returned 0 jobs; skipping sync & cleanup.", site.source_name)
                if can_report_update:
                    await self.api.update_scraper_run(
                        run_id,
                        {"status": "SUCCESS", "total_listed": 0, "finished": True},
                    )
                return stats

            stats.total_listed = len(stubs)
            listed_ids = [s.source_job_id for s in stubs]

            # 3. Check DB for already-processed active IDs (resume support)
            active_db_ids = await self.api.get_active_job_ids(site.source_name, company_id)
            pending_stubs = [s for s in stubs if s.source_job_id not in active_db_ids]
            stats.skipped_existing = len(stubs) - len(pending_stubs)

            if limit is not None:
                pending_stubs = pending_stubs[:limit]

            logger.info(
                "[%s] Listed=%d | Already in DB=%d | To process=%d",
                site.source_name,
                stats.total_listed,
                stats.skipped_existing,
                len(pending_stubs),
            )
            pending_count = len(pending_stubs)
            run_started = time.monotonic()

            def _compute_eta() -> int | None:
                done = stats.processed_new + stats.failed + stats.skipped_closed + stats.skipped_by_user
                remaining = max(0, pending_count - done)
                if remaining == 0:
                    return 0
                if done == 0:
                    return remaining * 5
                elapsed = max(0.1, time.monotonic() - run_started)
                return max(1, round(remaining * (elapsed / done)))

            if can_report_update:
                await self.api.update_scraper_run(
                    run_id,
                    {
                        "total_listed": stats.total_listed,
                        "pending_count": pending_count,
                        "skipped_existing": stats.skipped_existing,
                        "eta_seconds": _compute_eta(),
                    },
                )

            # 4. Producer-Consumer pipeline: overlap polite page fetching with AI extraction + embedding + DB upsert
            queue: asyncio.Queue[RawJobDetail | None] = asyncio.Queue(maxsize=4)

            async def producer() -> None:
                try:
                    for idx, stub in enumerate(pending_stubs, start=1):
                        if idx % 2 == 1 and can_report_update:
                            stop_req = await self.api.update_scraper_run(
                                run_id,
                                {
                                    "processed_new": stats.processed_new,
                                    "failed_count": stats.failed,
                                    "skipped_closed": stats.skipped_closed,
                                    "eta_seconds": _compute_eta(),
                                },
                            )
                            if stop_req:
                                logger.warning("[%s] Stop requested from Admin dashboard.", site.source_name)
                                stats.stopped_early = True
                                break

                        logger.info(
                            "[%s] (%d/%d) Fetching %s",
                            site.source_name,
                            idx,
                            len(pending_stubs),
                            stub.source_job_id,
                        )
                        try:
                            raw_detail = await site.fetch_job_detail(self.http, stub)
                            await queue.put(raw_detail)
                        except JobClosedError:
                            logger.info("[%s] Job %s is closed; skipping.", site.source_name, stub.source_job_id)
                            stats.skipped_closed += 1
                        except JobSkippedByUser:
                            logger.info("[%s] Skipped job %s by user.", site.source_name, stub.source_job_id)
                            stats.skipped_by_user += 1
                        except ScraperStoppedByUser:
                            logger.warning(
                                "[%s] Stopped by user. Progress saved up to job %s.",
                                site.source_name,
                                stub.source_job_id,
                            )
                            stats.stopped_early = True
                            break
                        except Exception as exc:
                            logger.exception("[%s] Failed fetching job %s; continuing.", site.source_name, stub.source_job_id)
                            stats.failed += 1
                            _record_error(stub.source_job_id, exc)

                        if idx < len(pending_stubs) and not stats.stopped_early:
                            await self.http.polite_sleep()
                finally:
                    await queue.put(None)

            async def consumer() -> None:
                while True:
                    raw_detail = await queue.get()
                    if raw_detail is None:
                        queue.task_done()
                        break
                    try:
                        extracted = await self.extractor.extract(raw_detail)
                        location_id = await self.api.get_or_create_location(extracted.location)
                        embedding = await asyncio.to_thread(self.embedder.embed, extracted)

                        payload = {
                            "source_job_id": raw_detail.source_job_id,
                            "url": raw_detail.url,
                            "title": extracted.title,
                            "description": extracted.description,
                            "employment_type": extracted.employment_type.value if extracted.employment_type else None,
                            "experience_min": extracted.experience_min,
                            "experience_max": extracted.experience_max,
                            "posted_at": extracted.posted_at.isoformat() if extracted.posted_at else None,
                            "seniority_level": extracted.seniority_level.value if extracted.seniority_level else None,
                            "department": extracted.department,
                            "work_mode": extracted.work_mode.value,
                            "company_id": str(company_id),
                            "location_id": str(location_id) if location_id else None,
                            "source": site.source_name,
                            "is_active": True,
                            "details_fetched": True,
                            "embedding": embedding,
                        }
                        await self.api.upsert_job(payload)
                        stats.processed_new += 1
                    except Exception as exc:
                        logger.exception(
                            "[%s] Failed ingesting job %s; continuing.",
                            site.source_name,
                            raw_detail.source_job_id,
                        )
                        stats.failed += 1
                        _record_error(raw_detail.source_job_id, exc)
                    finally:
                        queue.task_done()

            await asyncio.gather(producer(), consumer())

            # 5. Cleanup stale jobs only if we did not abort mid-run and no limit was applied
            if not stats.stopped_early and limit is None:
                stats.deactivated = await self.api.cleanup_jobs(site.source_name, company_id, listed_ids)
                logger.info("[%s] Cleanup deactivated %d outdated jobs.", site.source_name, stats.deactivated)

            if can_report_update:
                await self.api.update_scraper_run(
                    run_id,
                    {
                        "status": "STOPPED" if stats.stopped_early else "SUCCESS",
                        "total_listed": stats.total_listed,
                        "skipped_existing": stats.skipped_existing,
                        "processed_new": stats.processed_new,
                        "skipped_closed": stats.skipped_closed,
                        "skipped_by_user": stats.skipped_by_user,
                        "failed_count": stats.failed,
                        "deactivated_count": stats.deactivated,
                        "eta_seconds": 0,
                        "error_logs": error_logs,
                        "finished": True,
                    },
                )
        except Exception as exc:
            if can_report_update:
                await self.api.update_scraper_run(
                    run_id,
                    {
                        "status": "FAILED",
                        "error_message": f"{type(exc).__name__}: {exc}"[:1000],
                        "error_logs": error_logs,
                        "failed_count": stats.failed,
                        "finished": True,
                    },
                )
            raise
        finally:
            await site.close()

        return stats
