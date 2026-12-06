"""Run scheduled digest alerts (invoke via cron every 15-30 mins, or --force to test).

Usage:
    cd backend
    uv run python -m scripts.send_digests --force
"""

import argparse
import asyncio
import logging

from app.db.session import AsyncSessionLocal
from app.services.digest_sender import run_due_digests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def main(force: bool) -> None:
    async with AsyncSessionLocal() as session:
        stats = await run_due_digests(session, force=force)
        print(f"Digest run complete: {stats}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Send due JobRadar scheduled digest alerts")
    parser.add_argument("--force", action="store_true", help="Send all active alerts regardless of time/day")
    args = parser.parse_args()
    asyncio.run(main(args.force))
