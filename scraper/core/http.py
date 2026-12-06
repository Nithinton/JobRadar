import asyncio
import logging
import random
from collections.abc import Callable
from enum import Enum

import httpx

logger = logging.getLogger(__name__)

RATE_LIMIT_STATUS_CODES = {403, 429}
TRANSIENT_STATUS_CODES = {500, 502, 503, 504}


class PauseAction(str, Enum):
    PROCEED = "proceed"
    SKIP = "skip"
    STOP = "stop"


class ScraperStoppedByUser(Exception):
    """Raised when the user chooses to stop during a pause prompt."""


class JobSkippedByUser(Exception):
    """Raised when the user chooses to skip the current job and continue."""


class JobClosedError(Exception):
    """Raised when a job detail URL redirects to a closed-job page."""


def default_pause_prompt(message: str) -> PauseAction:
    """Pause in terminal and ask user to Proceed (Enter), Skip ('s'), or Stop ('q')."""
    print(f"\n[PAUSED] {message}")
    answer = input("Press Enter to PROCEED/retry, 's' to SKIP this job, or 'q' to STOP: ").strip().lower()
    if answer == "q":
        return PauseAction.STOP
    if answer == "s":
        return PauseAction.SKIP
    return PauseAction.PROCEED


class RateLimitSafeClient:
    """HTTP client with random jitter, auto-backoff, and human-in-the-loop pause on persistent blocks."""

    def __init__(
        self,
        delay_min: float = 2.0,
        delay_max: float = 4.5,
        max_auto_retries: int = 2,
        backoff_base_seconds: float = 10.0,
        on_pause: Callable[[str], PauseAction] = default_pause_prompt,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.delay_min = delay_min
        self.delay_max = delay_max
        self.max_auto_retries = max_auto_retries
        self.backoff_base_seconds = backoff_base_seconds
        self.on_pause = on_pause
        default_headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        if headers:
            default_headers.update(headers)
        self._client = httpx.AsyncClient(timeout=30.0, follow_redirects=True, headers=default_headers)

    async def __aenter__(self) -> "RateLimitSafeClient":
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *args) -> None:
        await self._client.__aexit__(*args)

    async def polite_sleep(self) -> None:
        await asyncio.sleep(random.uniform(self.delay_min, self.delay_max))

    def _handle_pause(self, message: str, cause: Exception | None = None) -> None:
        action = self.on_pause(message)
        if action == PauseAction.STOP:
            raise ScraperStoppedByUser("Stopped by user during pause.") from cause
        if action == PauseAction.SKIP:
            raise JobSkippedByUser("Skipped by user during pause.") from cause

    async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = await self._client.request(method, url, **kwargs)
            except httpx.RequestError as exc:
                attempt += 1
                if attempt <= self.max_auto_retries:
                    wait_s = self.backoff_base_seconds * attempt
                    logger.warning("Network error (%s). Retrying in %.1fs...", exc, wait_s)
                    await asyncio.sleep(wait_s)
                    continue

                self._handle_pause(f"Network error on {url}: {exc}", cause=exc)
                attempt = 0
                continue

            if response.status_code in RATE_LIMIT_STATUS_CODES or response.status_code in TRANSIENT_STATUS_CODES:
                attempt += 1
                if attempt <= self.max_auto_retries:
                    retry_after = response.headers.get("Retry-After")
                    wait_s = float(retry_after) if retry_after and retry_after.isdigit() else self.backoff_base_seconds * attempt
                    logger.warning(
                        "HTTP %d on %s. Auto-retrying in %.1fs (attempt %d/%d)...",
                        response.status_code,
                        url,
                        wait_s,
                        attempt,
                        self.max_auto_retries,
                    )
                    await asyncio.sleep(wait_s)
                    continue

                self._handle_pause(f"Blocked/Rate-limited with HTTP {response.status_code} on {url}.")
                attempt = 0
                continue

            response.raise_for_status()
            return response
