import asyncio
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.embedder import embed_query
from app.db.base import utc_now
from app.db.session import get_db
from app.models.enums import EmploymentType, SeniorityLevel, WorkMode
from app.models.job import Job
from app.schemas.job import (
    JobCleanupRequest,
    JobCreate,
    JobFilterParams,
    JobRead,
    JobSearchRequest,
    JobSearchResult,
    JobUpdate,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _apply_job_filters(
    stmt,
    *,
    keyword_query: str | None = None,
    company_ids: list[uuid.UUID] | None = None,
    location_ids: list[uuid.UUID] | None = None,
    sources: list[str] | None = None,
    employment_types: list[EmploymentType] | None = None,
    work_modes: list[WorkMode] | None = None,
    seniority_levels: list[SeniorityLevel] | None = None,
    departments: list[str] | None = None,
    experience_min: int | None = None,
    experience_max: int | None = None,
    is_active: bool | None = True,
    details_fetched: bool | None = None,
    posted_after: datetime | None = None,
    posted_before: datetime | None = None,
):
    if keyword_query and keyword_query.strip():
        q = f"%{keyword_query.strip()}%"
        stmt = stmt.where(or_(Job.title.ilike(q), Job.description.ilike(q)))
    if company_ids:
        stmt = stmt.where(Job.company_id.in_(company_ids))
    if location_ids:
        stmt = stmt.where(Job.location_id.in_(location_ids))
    if sources:
        stmt = stmt.where(Job.source.in_(sources))
    if employment_types:
        stmt = stmt.where(Job.employment_type.in_(employment_types))
    if work_modes:
        stmt = stmt.where(Job.work_mode.in_(work_modes))
    if seniority_levels:
        stmt = stmt.where(Job.seniority_level.in_(seniority_levels))
    if departments:
        dept_clauses = [Job.department.ilike(f"%{d.strip()}%") for d in departments if d and d.strip()]
        if dept_clauses:
            stmt = stmt.where(or_(*dept_clauses))
    if experience_min is not None:
        stmt = stmt.where((Job.experience_max.is_(None)) | (Job.experience_max >= experience_min))
    if experience_max is not None:
        stmt = stmt.where((Job.experience_min.is_(None)) | (Job.experience_min <= experience_max))
    if is_active is not None:
        stmt = stmt.where(Job.is_active == is_active)
    if details_fetched is not None:
        stmt = stmt.where(Job.details_fetched == details_fetched)
    if posted_after:
        stmt = stmt.where(Job.posted_at >= posted_after)
    if posted_before:
        stmt = stmt.where(Job.posted_at <= posted_before)
    return stmt


def _get_order_by(sort_by: str, distance=None) -> list:
    if sort_by == "newest":
        clauses = [Job.posted_at.desc().nulls_last(), Job.created_at.desc()]
    elif sort_by == "oldest":
        clauses = [Job.posted_at.asc().nulls_last(), Job.created_at.asc()]
    elif sort_by == "experience_asc":
        clauses = [Job.experience_min.asc().nulls_last(), Job.posted_at.desc().nulls_last()]
    elif sort_by == "experience_desc":
        clauses = [Job.experience_max.desc().nulls_last(), Job.experience_min.desc().nulls_last()]
    else:
        clauses = [distance.asc()] if distance is not None else [Job.posted_at.desc().nulls_last(), Job.created_at.desc()]
    if distance is not None and sort_by != "relevance":
        clauses.append(distance.asc())
    return clauses


@router.post("/", response_model=JobRead, status_code=status.HTTP_201_CREATED)
async def create_job(payload: JobCreate, db: AsyncSession = Depends(get_db)) -> Job:
    now = utc_now()
    data = payload.model_dump()
    data["first_seen_at"] = data["first_seen_at"] or now
    data["last_seen_at"] = data["last_seen_at"] or now

    job = Job(**data)
    db.add(job)
    try:
        await db.commit()
        await db.refresh(job)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job with source '{payload.source}' and source_job_id '{payload.source_job_id}' already exists.",
        ) from exc
    return job


@router.put("/upsert", response_model=JobRead)
async def upsert_job(payload: JobCreate, db: AsyncSession = Depends(get_db)) -> Job:
    """Create or update a job by (source, source_job_id). Preserves first_seen_at on updates."""
    now = utc_now()
    stmt = select(Job).where(Job.source == payload.source, Job.source_job_id == payload.source_job_id)
    existing = (await db.execute(stmt)).scalar_one_or_none()

    if existing:
        update_data = payload.model_dump(exclude={"source", "source_job_id", "first_seen_at"})
        update_data["last_seen_at"] = payload.last_seen_at or now
        for field, value in update_data.items():
            setattr(existing, field, value)
        await db.commit()
        await db.refresh(existing)
        return existing

    data = payload.model_dump()
    data["first_seen_at"] = data["first_seen_at"] or now
    data["last_seen_at"] = data["last_seen_at"] or now
    job = Job(**data)
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job


@router.get("/", response_model=list[JobRead])
async def list_jobs(
    query: str | None = Query(default=None, description="Case-insensitive keyword match on title or description"),
    company_ids: list[uuid.UUID] | None = Query(default=None),
    location_ids: list[uuid.UUID] | None = Query(default=None),
    sources: list[str] | None = Query(default=None),
    employment_types: list[EmploymentType] | None = Query(default=None),
    work_modes: list[WorkMode] | None = Query(default=None),
    seniority_levels: list[SeniorityLevel] | None = Query(default=None),
    departments: list[str] | None = Query(default=None),
    experience_min: int | None = Query(default=None, ge=0),
    experience_max: int | None = Query(default=None, ge=0),
    is_active: bool | None = Query(default=True),
    details_fetched: bool | None = Query(default=None),
    posted_after: datetime | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[Job]:
    stmt = _apply_job_filters(
        select(Job),
        keyword_query=query,
        company_ids=company_ids,
        location_ids=location_ids,
        sources=sources,
        employment_types=employment_types,
        work_modes=work_modes,
        seniority_levels=seniority_levels,
        departments=departments,
        experience_min=experience_min,
        experience_max=experience_max,
        is_active=is_active,
        details_fetched=details_fetched,
        posted_after=posted_after,
    )
    stmt = stmt.order_by(Job.posted_at.desc().nulls_last(), Job.created_at.desc()).offset(skip).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("/filter", response_model=list[JobRead])
async def filter_jobs_non_semantic(payload: JobFilterParams, db: AsyncSession = Depends(get_db)) -> list[Job]:
    """Non-semantic keyword + multi-value filter search using the same payload shape as /search."""
    stmt = _apply_job_filters(
        select(Job),
        keyword_query=payload.query,
        company_ids=payload.company_ids,
        location_ids=payload.location_ids,
        sources=payload.sources,
        employment_types=payload.employment_types,
        work_modes=payload.work_modes,
        seniority_levels=payload.seniority_levels,
        departments=payload.departments,
        experience_min=payload.experience_min,
        experience_max=payload.experience_max,
        is_active=payload.is_active,
        details_fetched=payload.details_fetched,
        posted_after=payload.posted_after,
        posted_before=payload.posted_before,
    )
    stmt = stmt.order_by(*_get_order_by(payload.sort_by)).offset(payload.skip).limit(payload.limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("/search", response_model=list[JobSearchResult])
async def search_jobs_semantic(payload: JobSearchRequest, db: AsyncSession = Depends(get_db)) -> list[JobSearchResult]:
    """Hybrid pgvector cosine-similarity search using the same multi-value filter payload as /filter."""
    if not payload.embedding and not (payload.query and payload.query.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either 'query' text or a pre-computed 'embedding' vector.",
        )

    query_vec = payload.embedding or await asyncio.to_thread(embed_query, payload.query.strip())
    distance = Job.embedding.cosine_distance(query_vec)
    similarity_expr = (1 - distance).label("similarity")

    stmt = select(Job, similarity_expr).where(Job.embedding.is_not(None))
    stmt = _apply_job_filters(
        stmt,
        company_ids=payload.company_ids,
        location_ids=payload.location_ids,
        sources=payload.sources,
        employment_types=payload.employment_types,
        work_modes=payload.work_modes,
        seniority_levels=payload.seniority_levels,
        departments=payload.departments,
        experience_min=payload.experience_min,
        experience_max=payload.experience_max,
        is_active=payload.is_active,
        details_fetched=payload.details_fetched,
        posted_after=payload.posted_after,
        posted_before=payload.posted_before,
    )
    if payload.min_similarity > -1.0:
        stmt = stmt.where((1 - distance) >= payload.min_similarity)

    stmt = stmt.order_by(*_get_order_by(payload.sort_by, distance=distance)).offset(payload.skip).limit(payload.limit)
    rows = (await db.execute(stmt)).all()
    return [JobSearchResult(job=job, similarity=round(float(sim), 4)) for job, sim in rows]


@router.get("/active-ids", response_model=list[str])
async def get_active_source_job_ids(
    source: str = Query(...),
    company_id: uuid.UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[str]:
    """Return active, fully-fetched source_job_id values so scrapers skip completed jobs and retry incomplete ones."""
    stmt = select(Job.source_job_id).where(
        Job.source == source,
        Job.is_active.is_(True),
        Job.details_fetched.is_(True),
    )
    if company_id:
        stmt = stmt.where(Job.company_id == company_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("/cleanup", response_model=dict[str, int])
async def cleanup_stale_jobs(payload: JobCleanupRequest, db: AsyncSession = Depends(get_db)) -> dict[str, int]:
    """Mark jobs inactive when they are no longer present in the career site listing."""
    if not payload.active_source_job_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="active_source_job_ids cannot be empty (safety guard against accidental full wipe).",
        )

    stmt = (
        update(Job)
        .where(
            Job.source == payload.source,
            Job.is_active.is_(True),
            Job.source_job_id.notin_(payload.active_source_job_ids),
        )
        .values(is_active=False, updated_at=utc_now())
    )
    if payload.company_id:
        stmt = stmt.where(Job.company_id == payload.company_id)

    result = await db.execute(stmt)
    await db.commit()
    return {"deactivated": result.rowcount or 0}


@router.get("/{job_id}", response_model=JobRead)
async def get_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Job:
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job


@router.patch("/{job_id}", response_model=JobRead)
async def update_job(job_id: uuid.UUID, payload: JobUpdate, db: AsyncSession = Depends(get_db)) -> Job:
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(job, field, value)

    await db.commit()
    await db.refresh(job)
    return job


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_job(
    job_id: uuid.UUID,
    hard: bool = Query(default=False, description="Set true to permanently delete instead of soft-deactivating"),
    db: AsyncSession = Depends(get_db),
) -> None:
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    if hard:
        await db.delete(job)
    else:
        job.is_active = False
    await db.commit()
