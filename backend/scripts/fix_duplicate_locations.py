"""Merge duplicate/partial location rows (with NULL country or state) into canonical seeded locations.

Usage:
    cd backend
    uv run python -m scripts.fix_duplicate_locations
"""

import asyncio
import logging
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, or_, select, update

from app.api.v1.locations import normalize_location_parts
from app.db.session import AsyncSessionLocal
from app.models.job import Job
from app.models.location import Location
from app.models.saved_search import SavedSearch
from app.models.user_profile import UserProfile

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

EXTRA_COUNTRY_ALIASES = {
    "korea, republic of": "South Korea",
}

EXTRA_CITY_ALIASES = {
    "wien": "Vienna",
    "lisboa": "Lisbon",
    "taguig city": "Taguig",
    "naga city": "Naga",
    "bois colombes cedex": "Bois-Colombes",
    "el salto, guadalajara": "Guadalajara",
    "al baha": "Al Bahah",
    "rueschlikikon": "Rüschlikon",
    "rueschlikon": "Rüschlikon",
}

COUNTRY_ONLY_PLACEHOLDERS = {"multiple cities", "no city"}


def _fold(val: str | None) -> str:
    if not val:
        return ""
    nfkd = unicodedata.normalize("NFKD", val.strip())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


async def fix_duplicate_locations() -> dict[str, int]:
    remapped_jobs = 0
    deleted_locations = 0
    unresolved = 0

    async with AsyncSessionLocal() as db:
        partial_stmt = select(Location).where(
            or_(
                Location.city.is_not(None) & or_(Location.state.is_(None), Location.country.is_(None)),
                Location.state.is_not(None) & Location.country.is_(None),
            )
        )
        partials = list((await db.execute(partial_stmt)).scalars().all())
        logger.info("Found %d partial/duplicate location rows.", len(partials))

        id_remap: dict[str, str] = {}

        for loc in partials:
            country, state, city = normalize_location_parts(loc.country, loc.state, loc.city)
            if country:
                country = EXTRA_COUNTRY_ALIASES.get(country.lower(), country)
            if city:
                city = EXTRA_CITY_ALIASES.get(city.lower(), city)

            target: Location | None = None

            if city and city.lower() not in COUNTRY_ONLY_PLACEHOLDERS:
                # 1. Exact case-insensitive complete match
                stmt = select(Location).where(
                    Location.id != loc.id,
                    Location.country.is_not(None),
                    Location.state.is_not(None),
                    func.lower(Location.city) == city.lower(),
                )
                if country:
                    stmt = stmt.where(func.lower(Location.country) == country.lower())
                if state:
                    target = (
                        await db.execute(stmt.where(func.lower(Location.state) == state.lower()).limit(1))
                    ).scalar_one_or_none()
                if target is None:
                    target = (await db.execute(stmt.limit(1))).scalar_one_or_none()

                # 2. Accent-folded match within same country (e.g. Bogota -> Bogotá, Krakow -> Kraków)
                if target is None and country:
                    folded_city = _fold(city)
                    country_rows = (
                        await db.execute(
                            select(Location).where(
                                Location.id != loc.id,
                                func.lower(Location.country) == country.lower(),
                                Location.state.is_not(None),
                            )
                        )
                    ).scalars().all()
                    for cand in country_rows:
                        if cand.city and _fold(cand.city) == folded_city:
                            target = cand
                            break
                    # 3. Check if city name is actually a state name (e.g. Seoul -> South Korea, Seoul, None)
                    if target is None:
                        for cand in country_rows:
                            if cand.city is None and _fold(cand.state) == folded_city:
                                target = cand
                                break

            # 4. Fallback for placeholders ("Multiple Cities", "No City") or unseeded sub-districts -> country-level row
            if target is None and country:
                target = (
                    await db.execute(
                        select(Location).where(
                            Location.id != loc.id,
                            func.lower(Location.country) == country.lower(),
                            Location.state.is_(None),
                            Location.city.is_(None),
                        ).limit(1)
                    )
                ).scalar_one_or_none()

            if target is None:
                job_count = (
                    await db.execute(select(func.count(Job.id)).where(Job.location_id == loc.id))
                ).scalar_one()
                if job_count == 0:
                    await db.delete(loc)
                    deleted_locations += 1
                else:
                    unresolved += 1
                    logger.info(
                        "Unresolved partial location kept (has %d jobs): (%r, %r, %r)",
                        job_count,
                        loc.country,
                        loc.state,
                        loc.city,
                    )
                continue

            res = await db.execute(
                update(Job).where(Job.location_id == loc.id).values(location_id=target.id)
            )
            remapped_jobs += res.rowcount or 0
            id_remap[str(loc.id)] = str(target.id)
            await db.delete(loc)
            deleted_locations += 1

        if id_remap:
            searches = list((await db.execute(select(SavedSearch))).scalars().all())
            for view in searches:
                loc_ids = (view.filters or {}).get("location_ids") or []
                new_ids = list(dict.fromkeys(id_remap.get(str(lid), str(lid)) for lid in loc_ids))
                if new_ids != loc_ids:
                    view.filters = {**view.filters, "location_ids": new_ids}

            profiles = list((await db.execute(select(UserProfile))).scalars().all())
            for prof in profiles:
                loc_ids = prof.preferred_location_ids or []
                new_ids = list(dict.fromkeys(id_remap.get(str(lid), str(lid)) for lid in loc_ids))
                if new_ids != loc_ids:
                    prof.preferred_location_ids = new_ids

        await db.commit()

    return {
        "remapped_jobs": remapped_jobs,
        "deleted_locations": deleted_locations,
        "unresolved_kept": unresolved,
    }


def main() -> None:
    summary = asyncio.run(fix_duplicate_locations())
    print(summary)


if __name__ == "__main__":
    main()
