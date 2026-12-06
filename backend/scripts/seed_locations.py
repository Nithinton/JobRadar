"""Seed the locations table from dr5hn/countries-states-cities-database.

Usage:
    cd backend
    uv run python -m scripts.seed_locations
"""

import asyncio
import logging
import uuid

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.session import AsyncSessionLocal
from app.models.location import Location

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

DATA_URL = (
    "https://raw.githubusercontent.com/dr5hn/countries-states-cities-database/"
    "master/json/countries%2Bstates%2Bcities.json"
)
BATCH_SIZE = 5000


def build_location_rows(countries_data: list[dict]) -> list[dict]:
    """Flatten nested country -> state -> city JSON into unique location rows."""
    rows: list[dict] = []
    seen: set[tuple[str | None, str | None, str | None]] = set()

    def add_row(country: str | None, state: str | None, city: str | None) -> None:
        key = (country, state, city)
        if key not in seen:
            seen.add(key)
            rows.append(
                {
                    "id": uuid.uuid4(),
                    "country": country,
                    "state": state,
                    "city": city,
                }
            )

    for country_obj in countries_data:
        country_name = (country_obj.get("name") or "").strip() or None
        if not country_name:
            continue

        # Country-level location
        add_row(country_name, None, None)

        for state_obj in country_obj.get("states") or []:
            state_name = (state_obj.get("name") or "").strip() or None
            if state_name:
                # State-level location
                add_row(country_name, state_name, None)

            for city_obj in state_obj.get("cities") or []:
                city_name = (city_obj.get("name") or "").strip() or None
                if city_name:
                    # City-level location
                    add_row(country_name, state_name, city_name)

    return rows


async def seed_locations() -> int:
    logger.info("Downloading location dataset from GitHub...")
    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        response = await client.get(DATA_URL)
        response.raise_for_status()
        countries_data = response.json()

    rows = build_location_rows(countries_data)
    logger.info("Prepared %d unique location rows. Inserting in batches...", len(rows))

    inserted_total = 0
    async with AsyncSessionLocal() as session:
        for start in range(0, len(rows), BATCH_SIZE):
            batch = rows[start : start + BATCH_SIZE]
            stmt = (
                pg_insert(Location)
                .values(batch)
                .on_conflict_do_nothing(constraint="uq_location_country_state_city")
            )
            result = await session.execute(stmt)
            inserted_total += result.rowcount or 0
        await session.commit()

    logger.info("Done. Newly inserted rows: %d", inserted_total)
    return inserted_total


if __name__ == "__main__":
    asyncio.run(seed_locations())
