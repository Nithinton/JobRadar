import logging
import re
import uuid

import httpx

from core.models import CompanySeed, ExtractedLocation

logger = logging.getLogger(__name__)

CITY_ALIASES: dict[str, str] = {
    "bangalore": "Bengaluru",
    "gurgaon": "Gurugram",
    "calcutta": "Kolkata",
    "madras": "Chennai",
    "bombay": "Mumbai",
    "poona": "Pune",
    "trivandrum": "Thiruvananthapuram",
    "cochin": "Kochi",
    "mysore": "Mysuru",
}


def normalize_location(location: ExtractedLocation) -> ExtractedLocation:
    country = location.country.strip() if location.country else None
    state_parts = [p.strip() for p in re.split(r"[,/|;]+", location.state) if p.strip()] if location.state else []
    city_parts = [p.strip() for p in re.split(r"[,/|;]+", location.city) if p.strip()] if location.city else []

    state = state_parts[0] if state_parts else None
    city = city_parts[0] if city_parts else None

    if country and country.lower() in {"in", "ind", "india"}:
        country = "India"
    if city:
        city = CITY_ALIASES.get(city.lower(), city.title() if city.isupper() else city)
    if state and state.isupper():
        state = state.title()

    return ExtractedLocation(country=country, state=state, city=city)


class JobRadarAPIClient:
    """Thin async client for the JobRadar FastAPI CRUD endpoints."""

    def __init__(self, base_url: str, worker_api_key: str = "jobradar-local-worker") -> None:
        self.base_url = base_url.rstrip("/")
        self.worker_api_key = worker_api_key
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=30.0)

    async def __aenter__(self) -> "JobRadarAPIClient":
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *args) -> None:
        await self._client.__aexit__(*args)

    async def get_or_create_company(self, seed: CompanySeed) -> uuid.UUID:
        resp = await self._client.get("/companies/", params={"name": seed.name, "limit": 50})
        resp.raise_for_status()
        for item in resp.json():
            if item["name"].lower() == seed.name.lower():
                return uuid.UUID(item["id"])

        create_resp = await self._client.post("/companies/", json=seed.model_dump(mode="json"))
        create_resp.raise_for_status()
        return uuid.UUID(create_resp.json()["id"])

    async def get_or_create_location(self, location: ExtractedLocation | None) -> uuid.UUID | None:
        if not location or not any([location.country, location.state, location.city]):
            return None

        norm = normalize_location(location)
        c_low = (norm.country or "").lower()
        s_low = (norm.state or "").lower()
        city_low = (norm.city or "").lower()

        search_term = norm.city or norm.state or norm.country
        params: dict[str, str | int] = {"q": search_term, "limit": 200}

        lookup = await self._client.get("/locations/", params=params)
        if lookup.status_code == 200:
            matches = lookup.json()
            complete_matches = [
                row for row in matches if row.get("country") and row.get("state") and row.get("city")
            ]

            # 1. Exact (country, state, city) match among complete rows
            if c_low and s_low and city_low:
                for row in complete_matches:
                    if (
                        row["country"].strip().lower() == c_low
                        and row["state"].strip().lower() == s_low
                        and row["city"].strip().lower() == city_low
                    ):
                        return uuid.UUID(row["id"])

            # 2. Existing complete seeded (country + city) or (state + city) row
            if city_low and (c_low or s_low):
                for row in complete_matches:
                    row_city = row["city"].strip().lower()
                    row_country = row["country"].strip().lower()
                    row_state = row["state"].strip().lower()
                    if row_city == city_low and ((c_low and row_country == c_low) or (s_low and row_state == s_low)):
                        return uuid.UUID(row["id"])

            # 3. If city-level wasn't found (e.g. "Delhi, Delhi, India"), check state-level (country, state, None)
            if c_low and (s_low or city_low):
                state_target = s_low or city_low
                for row in matches:
                    if (
                        (row.get("country") or "").strip().lower() == c_low
                        and (row.get("state") or "").strip().lower() == state_target
                        and row.get("city") is None
                    ):
                        return uuid.UUID(row["id"])

            # 4. Country-only match
            if c_low and not s_low and not city_low:
                for row in matches:
                    if (
                        (row.get("country") or "").strip().lower() == c_low
                        and row.get("state") is None
                        and row.get("city") is None
                    ):
                        return uuid.UUID(row["id"])

        resp = await self._client.post("/locations/", json=norm.model_dump())
        resp.raise_for_status()
        return uuid.UUID(resp.json()["id"])

    async def get_active_job_ids(self, source: str, company_id: uuid.UUID) -> set[str]:
        resp = await self._client.get(
            "/jobs/active-ids",
            params={"source": source, "company_id": str(company_id)},
        )
        resp.raise_for_status()
        return set(resp.json())

    async def upsert_job(self, payload: dict) -> dict:
        resp = await self._client.put("/jobs/upsert", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def cleanup_jobs(self, source: str, company_id: uuid.UUID, active_ids: list[str]) -> int:
        resp = await self._client.post(
            "/jobs/cleanup",
            json={
                "source": source,
                "company_id": str(company_id),
                "active_source_job_ids": active_ids,
            },
        )
        resp.raise_for_status()
        return int(resp.json().get("deactivated", 0))

    # --- Admin Telemetry & Worker Helpers ---

    def _worker_headers(self) -> dict[str, str]:
        return {"X-Worker-Key": self.worker_api_key}

    async def send_heartbeat(
        self,
        worker_name: str,
        status: str = "ONLINE",
        current_task: str | None = None,
        last_error: str | None = None,
        meta: dict | None = None,
    ) -> None:
        try:
            await self._client.post(
                "/admin/telemetry/heartbeat",
                headers=self._worker_headers(),
                json={
                    "worker_name": worker_name,
                    "status": status,
                    "current_task": current_task,
                    "last_error": last_error,
                    "meta": meta or {},
                },
            )
        except Exception as exc:
            logger.debug("Telemetry heartbeat failed: %s", exc)

    async def get_scraper_configs(self) -> list[dict]:
        resp = await self._client.get("/admin/telemetry/configs", headers=self._worker_headers())
        resp.raise_for_status()
        return resp.json()

    async def consume_scraper_trigger(self, site_key: str) -> None:
        await self._client.post(
            f"/admin/telemetry/configs/{site_key}/consume-trigger",
            headers=self._worker_headers(),
        )

    async def cleanup_orphaned_runs(self) -> None:
        try:
            await self._client.post("/admin/telemetry/cleanup-orphans", headers=self._worker_headers())
        except Exception as exc:
            logger.debug("Telemetry heartbeat failed: %s", exc)

    async def start_scraper_run(self, site_key: str, source_name: str, triggered_by: str = "cli") -> str | None:
        try:
            resp = await self._client.post(
                "/admin/telemetry/runs",
                headers=self._worker_headers(),
                json={"site_key": site_key, "source_name": source_name, "triggered_by": triggered_by},
            )
            if resp.status_code in {200, 201}:
                return resp.json().get("id")
        except Exception as exc:
            logger.debug("Telemetry heartbeat failed: %s", exc)
        return None

    async def update_scraper_run(self, run_id: str | None, payload: dict) -> bool:
        """Report run progress/completion; returns True if admin requested stop."""
        if not run_id:
            return False
        try:
            resp = await self._client.patch(
                f"/admin/telemetry/runs/{run_id}",
                headers=self._worker_headers(),
                json=payload,
            )
            if resp.status_code == 200:
                return bool(resp.json().get("stop_requested", False))
        except Exception as exc:
            logger.debug("Telemetry heartbeat failed: %s", exc)
        return False
