import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.models import JobStub

logger = logging.getLogger(__name__)


class ListingCache:
    """File-based cache for site listing stubs so reruns don't re-fetch all listing pages."""

    def __init__(self, cache_dir: Path | str = ".cache/listings", ttl_hours: float = 12.0) -> None:
        self.cache_dir = Path(cache_dir)
        self.ttl = timedelta(hours=ttl_hours)

    def _path_for(self, source_name: str) -> Path:
        safe_name = source_name.replace("/", "_").replace(":", "_")
        return self.cache_dir / f"{safe_name}.json"

    def load(self, source_name: str) -> list[JobStub] | None:
        path = self._path_for(source_name)
        if not path.exists():
            return None

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            fetched_at = datetime.fromisoformat(payload["fetched_at"])
            if fetched_at.tzinfo is None:
                fetched_at = fetched_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - fetched_at > self.ttl:
                logger.info("[%s] Listing cache expired; will fetch fresh listings.", source_name)
                return None

            stubs = [JobStub.model_validate(item) for item in payload.get("stubs", [])]
            logger.info("[%s] Loaded %d listings from cache (fetched %s).", source_name, len(stubs), payload["fetched_at"])
            return stubs
        except Exception:
            logger.warning("[%s] Failed to read listing cache; will fetch fresh listings.", source_name)
            return None

    def save(self, source_name: str, stubs: list[JobStub]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._path_for(source_name)
        payload = {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "stubs": [s.model_dump(mode="json") for s in stubs],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        logger.info("[%s] Cached %d listings to %s.", source_name, len(stubs), path)
