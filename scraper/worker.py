"""Background scraper worker that runs scheduled/triggered scrapers in parallel.

Usage:
    cd scraper
    uv run python worker.py
"""

import asyncio
import logging
import signal
from datetime import datetime, timedelta, timezone

from core.api_client import JobRadarAPIClient
from core.cache import ListingCache
from core.config import scraper_settings
from core.embedder import LocalEmbedder
from core.extractor import AIJobExtractor
from core.http import RateLimitSafeClient
from core.runner import ScraperRunner
from sites import SITE_REGISTRY

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("scraper_worker")


async def _run_site_task(
    api: JobRadarAPIClient,
    extractor: AIJobExtractor,
    embedder: LocalEmbedder,
    cache: ListingCache,
    cfg: dict,
    triggered_by: str,
) -> None:
    site_key = cfg["site_key"]
    site_cls = SITE_REGISTRY[site_key]
    query = cfg.get("query") or ""
    max_pages = cfg.get("max_pages")
    site = site_cls(query=query, max_pages=max_pages) if site_key in {"ibm", "deloitte", "tcs"} else site_cls()

    async with RateLimitSafeClient(
        delay_min=scraper_settings.request_delay_min,
        delay_max=scraper_settings.request_delay_max,
        max_auto_retries=scraper_settings.max_auto_retries,
        backoff_base_seconds=scraper_settings.backoff_base_seconds,
    ) as http:
        runner = ScraperRunner(api=api, http=http, extractor=extractor, embedder=embedder, listing_cache=cache)
        await runner.run(
            site,
            refresh_listings=True,
            site_key=site_key,
            triggered_by=triggered_by,
        )


async def run_worker(poll_seconds: int = 15) -> None:
    stop_event = asyncio.Event()

    def _handle_stop(*_: object) -> None:
        logger.info("Shutdown signal received; stopping scraper worker...")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, _handle_stop)
        except NotImplementedError:
            pass

    running_tasks: dict[str, asyncio.Task] = {}
    last_error: str | None = None

    async with JobRadarAPIClient(scraper_settings.api_base_url, scraper_settings.worker_api_key) as api:
        extractor = AIJobExtractor(
            api_url=scraper_settings.llm_api_url,
            api_key=scraper_settings.llm_api_key,
            model=scraper_settings.llm_model,
        )
        embedder = LocalEmbedder(model_name=scraper_settings.embedding_model)
        cache = ListingCache(ttl_hours=scraper_settings.listing_cache_ttl_hours)

        logger.info("Parallel scraper worker started (polling every %ds).", poll_seconds)
        await api.cleanup_orphaned_runs()
        while not stop_event.is_set():
            # Clean up completed tasks and capture any unexpected exception
            for key in list(running_tasks.keys()):
                task = running_tasks[key]
                if task.done():
                    running_tasks.pop(key)
                    exc = task.exception()
                    if exc:
                        last_error = f"{key}: {exc}"
                        logger.error("Parallel scraper task %s failed: %s", key, exc)

            try:
                configs = await api.get_scraper_configs()
                now = datetime.now(timezone.utc)

                for cfg in configs:
                    if stop_event.is_set():
                        break
                    site_key = cfg["site_key"]
                    if site_key not in SITE_REGISTRY or site_key in running_tasks:
                        continue

                    trigger_requested = bool(cfg.get("trigger_requested"))
                    is_enabled = bool(cfg.get("is_enabled"))
                    interval_hours = int(cfg.get("interval_hours") or 12)
                    last_run_raw = cfg.get("last_run_at")
                    last_run_dt = (
                        datetime.fromisoformat(last_run_raw.replace("Z", "+00:00")) if last_run_raw else None
                    )
                    due_by_schedule = is_enabled and (
                        last_run_dt is None or (now - last_run_dt) >= timedelta(hours=interval_hours)
                    )

                    if not trigger_requested and not due_by_schedule:
                        continue

                    triggered_by = "manual" if trigger_requested else "scheduler"
                    await api.consume_scraper_trigger(site_key)
                    logger.info("Launching parallel scraper task for %s (%s)", site_key, triggered_by)
                    running_tasks[site_key] = asyncio.create_task(
                        _run_site_task(api, extractor, embedder, cache, cfg, triggered_by)
                    )

                active_names = sorted(running_tasks.keys())
                await api.send_heartbeat(
                    "scraper_worker",
                    status="ONLINE" if active_names else "IDLE",
                    current_task=f"Running in parallel: {', '.join(active_names)}" if active_names else "Polling schedule & triggers",
                    last_error=last_error,
                    meta={"active_sites": active_names},
                )
            except Exception as exc:
                last_error = str(exc)
                logger.exception("Scraper worker loop error.")
                await api.send_heartbeat("scraper_worker", status="ERROR", last_error=last_error)

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                continue

        if running_tasks:
            await asyncio.gather(*running_tasks.values(), return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(run_worker())
