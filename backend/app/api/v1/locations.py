import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.location import Location
from app.schemas.location import LocationCreate, LocationRead, LocationUpdate

router = APIRouter(prefix="/locations", tags=["locations"])

_CITY_ALIASES: dict[str, str] = {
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


def _split_multi_location(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in re.split(r"[,/|;]+", value) if part.strip()]


def normalize_location_parts(
    country: str | None, state: str | None, city: str | None
) -> tuple[str | None, str | None, str | None]:
    c = country.strip() if country and country.strip() else None
    state_parts = _split_multi_location(state)
    city_parts = _split_multi_location(city)
    s = state_parts[0] if state_parts else None
    ci = city_parts[0] if city_parts else None
    if c and c.lower() in {"in", "ind", "india"}:
        c = "India"
    if ci:
        ci = _CITY_ALIASES.get(ci.lower(), ci.title() if ci.isupper() else ci)
    if s and s.isupper():
        s = s.title()
    return (c, s, ci)


def _null_safe_eq(column, value):
    return column.is_(None) if value is None else column == value


@router.post("/", response_model=LocationRead, status_code=status.HTTP_201_CREATED)
async def create_or_get_location(payload: LocationCreate, db: AsyncSession = Depends(get_db)) -> Location:
    """Resolve to an existing complete seeded location if available, or create a new row."""
    country, state, city = normalize_location_parts(payload.country, payload.state, payload.city)

    # 1. Exact match first
    stmt = select(Location).where(
        _null_safe_eq(Location.country, country),
        _null_safe_eq(Location.state, state),
        _null_safe_eq(Location.city, city),
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        return existing

    # 2. Match existing complete (country, state, city) seeded row by city or state (India-first)
    if city:
        city_stmt = select(Location).where(
            Location.country.is_not(None),
            Location.state.is_not(None),
            func.lower(Location.city) == city.lower(),
        )
        india_city = (
            await db.execute(city_stmt.where(Location.country == "India").limit(1))
        ).scalar_one_or_none()
        if india_city:
            return india_city
        if country:
            country_city = (
                await db.execute(city_stmt.where(func.lower(Location.country) == country.lower()).limit(1))
            ).scalar_one_or_none()
            if country_city:
                return country_city
        complete_city = (await db.execute(city_stmt.limit(1))).scalar_one_or_none()
        if complete_city:
            return complete_city

    if state:
        state_stmt = select(Location).where(
            Location.country == "India",
            func.lower(Location.state) == state.lower(),
            Location.city.is_(None),
        )
        india_state = (await db.execute(state_stmt.limit(1))).scalar_one_or_none()
        if india_state:
            return india_state

    location = Location(country=country, state=state, city=city)
    db.add(location)
    try:
        await db.commit()
        await db.refresh(location)
    except IntegrityError as exc:
        await db.rollback()
        existing = (await db.execute(stmt)).scalar_one_or_none()
        if existing:
            return existing
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Location already exists.") from exc
    return location


@router.get("/", response_model=list[LocationRead])
async def list_locations(
    q: str | None = Query(default=None, description="Search across country, state, or city"),
    country: str | None = Query(default=None),
    state: str | None = Query(default=None),
    city: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[Location]:
    stmt = select(Location)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Location.country.ilike(pattern),
                Location.state.ilike(pattern),
                Location.city.ilike(pattern),
            )
        )
    if country:
        stmt = stmt.where(Location.country.ilike(f"%{country}%"))
    if state:
        stmt = stmt.where(Location.state.ilike(f"%{state}%"))
    if city:
        stmt = stmt.where(Location.city.ilike(f"%{city}%"))

    stmt = (
        stmt.order_by(
            Location.city.is_not(None),
            Location.state.is_not(None),
            Location.country,
            Location.state,
            Location.city,
        )
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{location_id}", response_model=LocationRead)
async def get_location(location_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Location:
    location = await db.get(Location, location_id)
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found.")
    return location


@router.patch("/{location_id}", response_model=LocationRead)
async def update_location(
    location_id: uuid.UUID, payload: LocationUpdate, db: AsyncSession = Depends(get_db)
) -> Location:
    location = await db.get(Location, location_id)
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(location, field, value)

    try:
        await db.commit()
        await db.refresh(location)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Location update violates unique constraint.",
        ) from exc
    return location


@router.delete("/{location_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_location(location_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> None:
    location = await db.get(Location, location_id)
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found.")
    await db.delete(location)
    await db.commit()
