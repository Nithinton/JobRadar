"""CLI entrypoint to run any registered career site scraper.

Usage:
    cd scraper
    uv run python run.py --site ibm --limit 5
"""

import argparse
import asyncio
import logging

from core.api_client import JobRadarAPIClient
from core.cache import ListingCache
from core.config import scraper_settings
from core.embedder import LocalEmbedder
from core.extractor import AIJobExtractor
from core.http import RateLimitSafeClient
from core.runner import ScraperRunner
from sites import SITE_REGISTRY

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def main(site_key: str, limit: int | None, query: str, refresh_listings: bool) -> None:
    site_cls = SITE_REGISTRY.get(site_key)
    if not site_cls:
        raise SystemExit(f"Unknown site '{site_key}'. Available: {', '.join(SITE_REGISTRY)}")

    site = site_cls(query=query) if site_key in {"ibm", "deloitte", "tcs"} else site_cls()

    async with (
        JobRadarAPIClient(scraper_settings.api_base_url, scraper_settings.worker_api_key) as api,
        RateLimitSafeClient(
            delay_min=scraper_settings.request_delay_min,
            delay_max=scraper_settings.request_delay_max,
            max_auto_retries=scraper_settings.max_auto_retries,
            backoff_base_seconds=scraper_settings.backoff_base_seconds,
        ) as http,
    ):
        extractor = AIJobExtractor(
            api_url=scraper_settings.llm_api_url,
            api_key=scraper_settings.llm_api_key,
            model=scraper_settings.llm_model,
        )
        embedder = LocalEmbedder(model_name=scraper_settings.embedding_model)
        cache = ListingCache(ttl_hours=scraper_settings.listing_cache_ttl_hours)
        runner = ScraperRunner(api=api, http=http, extractor=extractor, embedder=embedder, listing_cache=cache)

        stats = await runner.run(
            site,
            limit=limit,
            refresh_listings=refresh_listings,
            site_key=site_key,
            triggered_by="cli",
        )
        print(
            f"\nSync complete for {site.source_name}: "
            f"listed={stats.total_listed}, skipped={stats.skipped_existing}, "
            f"new={stats.processed_new}, closed={stats.skipped_closed}, "
            f"user_skipped={stats.skipped_by_user}, failed={stats.failed}, "
            f"deactivated={stats.deactivated}, stopped_early={stats.stopped_early}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a JobRadar career site scraper")
    parser.add_argument("--site", required=True, choices=list(SITE_REGISTRY.keys()))
    parser.add_argument("--limit", type=int, default=None, help="Optional cap on new jobs to process (skips cleanup)")
    parser.add_argument("--query", type=str, default="", help="Optional search query filter")
    parser.add_argument("--refresh-listings", action="store_true", help="Ignore 12h listing cache and fetch fresh listings")
    args = parser.parse_args()

    asyncio.run(main(args.site, args.limit, args.query, args.refresh_listings))
