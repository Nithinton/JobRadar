import argparse
import asyncio
import logging
import signal
import sys
from pathlib import Path

# Allow running directly from backend/ without PYTHONPATH tweaks
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.base import utc_now
from app.db.session import AsyncSessionLocal
from app.models.admin import WorkerHeartbeat
from app.services.digest_sender import run_due_digests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("digest_scheduler")


async def _record_heartbeat(status_val: str, current_task: str | None, last_error: str | None, meta: dict) -> None:
    try:
        async with AsyncSessionLocal() as db:
            hb = await db.get(WorkerHeartbeat, "digest_scheduler")
            now = utc_now()
            if hb:
                hb.status = status_val
                hb.current_task = current_task
                hb.last_error = last_error
                hb.meta = meta
                hb.last_heartbeat_at = now
            else:
                db.add(
                    WorkerHeartbeat(
                        worker_name="digest_scheduler",
                        status=status_val,
                        current_task=current_task,
                        last_error=last_error,
                        meta=meta,
                        last_heartbeat_at=now,
                    )
                )
            await db.commit()
    except Exception:
        logger.debug("Could not record digest_scheduler heartbeat.", exc_info=True)


async def _run_loop(interval_minutes: int) -> None:
    stop_event = asyncio.Event()

    def _handle_stop(*_: object) -> None:
        logger.info("Shutdown signal received; stopping digest scheduler...")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, _handle_stop)
        except NotImplementedError:
            pass

    logger.info("Digest scheduler started (checking every %d minutes).", interval_minutes)
    while not stop_event.is_set():
        try:
            await _record_heartbeat("ONLINE", "Checking due digest alerts", None, {"interval_minutes": interval_minutes})
            async with AsyncSessionLocal() as db:
                summary = await run_due_digests(db, force=False)
                logger.info("Digest cycle complete: %s", summary)
            await _record_heartbeat("IDLE", "Waiting for next cycle", None, {"last_summary": summary, "interval_minutes": interval_minutes})
        except Exception as exc:
            logger.exception("Error during digest scheduler cycle.")
            await _record_heartbeat("ERROR", "Last cycle failed", str(exc), {"interval_minutes": interval_minutes})

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_minutes * 60)
        except asyncio.TimeoutError:
            continue


def main() -> None:
    parser = argparse.ArgumentParser(description="Run JobRadar scheduled digest alerts periodically.")
    parser.add_argument(
        "--interval",
        type=int,
        default=15,
        help="Check interval in minutes (default: 15).",
    )
    args = parser.parse_args()
    asyncio.run(_run_loop(max(1, args.interval)))


if __name__ == "__main__":
    main()
