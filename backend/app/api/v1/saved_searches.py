import asyncio
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.jobs import _apply_job_filters, _get_order_by
from app.core.embedder import embed_query
from app.core.security import get_current_user
from app.db.session import get_db
from app.models.job import Job
from app.models.saved_search import SavedSearch
from app.models.user import User
from app.schemas.job import JobFilterParams
from app.schemas.saved_search import (
    SavedSearchCreate,
    SavedSearchJobItem,
    SavedSearchRead,
    SavedSearchResultsResponse,
    SavedSearchUpdate,
)

router = APIRouter(prefix="/saved-searches", tags=["saved-searches"])


async def _get_owned_view(view_id: uuid.UUID, user_id: uuid.UUID, db: AsyncSession) -> SavedSearch:
    stmt = select(SavedSearch).where(SavedSearch.id == view_id, SavedSearch.user_id == user_id)
    view = (await db.execute(stmt)).scalar_one_or_none()
    if not view:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved search view not found.")
    return view


async def _compute_view_embedding(is_semantic: bool, filters: JobFilterParams) -> list[float] | None:
    if is_semantic and filters.query and filters.query.strip():
        return await asyncio.to_thread(embed_query, filters.query.strip())
    return None


@router.post("/", response_model=SavedSearchRead, status_code=status.HTTP_201_CREATED)
async def create_saved_search(
    payload: SavedSearchCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SavedSearch:
    if payload.is_semantic and not (payload.filters.query and payload.filters.query.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Semantic saved views require a non-empty 'filters.query'.",
        )

    embedding = await _compute_view_embedding(payload.is_semantic, payload.filters)
    view = SavedSearch(
        user_id=current_user.id,
        name=payload.name.strip(),
        is_semantic=payload.is_semantic,
        filters=payload.filters.model_dump(mode="json"),
        min_similarity=payload.min_similarity,
        embedding=embedding,
    )
    db.add(view)
    try:
        await db.commit()
        await db.refresh(view)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You already have a saved view named '{payload.name.strip()}'.",
        ) from exc
    return view


@router.get("/", response_model=list[SavedSearchRead])
async def list_saved_searches(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SavedSearch]:
    stmt = select(SavedSearch).where(SavedSearch.user_id == current_user.id).order_by(SavedSearch.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{view_id}", response_model=SavedSearchRead)
async def get_saved_search(
    view_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SavedSearch:
    return await _get_owned_view(view_id, current_user.id, db)


@router.patch("/{view_id}", response_model=SavedSearchRead)
async def update_saved_search(
    view_id: uuid.UUID,
    payload: SavedSearchUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SavedSearch:
    view = await _get_owned_view(view_id, current_user.id, db)

    if payload.name is not None:
        view.name = payload.name.strip()
    if payload.is_semantic is not None:
        view.is_semantic = payload.is_semantic
    if payload.min_similarity is not None:
        view.min_similarity = payload.min_similarity
    if payload.filters is not None:
        view.filters = payload.filters.model_dump(mode="json")

    if payload.is_semantic is not None or payload.filters is not None:
        filters_obj = JobFilterParams.model_validate(view.filters)
        if view.is_semantic and not (filters_obj.query and filters_obj.query.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Semantic saved views require a non-empty 'filters.query'.",
            )
        view.embedding = await _compute_view_embedding(view.is_semantic, filters_obj)

    try:
        await db.commit()
        await db.refresh(view)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A saved view with that name already exists.",
        ) from exc
    return view


@router.delete("/{view_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_saved_search(
    view_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    view = await _get_owned_view(view_id, current_user.id, db)
    await db.delete(view)
    await db.commit()


@router.get("/{view_id}/results", response_model=SavedSearchResultsResponse)
async def run_saved_search(
    view_id: uuid.UUID,
    skip: int | None = Query(default=None, ge=0),
    limit: int | None = Query(default=None, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SavedSearchResultsResponse:
    """Execute a saved view's filter (semantic or non-semantic) and return matching jobs."""
    view = await _get_owned_view(view_id, current_user.id, db)
    filters = JobFilterParams.model_validate(view.filters)
    effective_skip = filters.skip if skip is None else skip
    effective_limit = filters.limit if limit is None else limit

    if view.is_semantic:
        query_vec = view.embedding
        if query_vec is None and filters.query and filters.query.strip():
            query_vec = await asyncio.to_thread(embed_query, filters.query.strip())

        if query_vec is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Saved semantic view has no query/embedding.",
            )

        distance = Job.embedding.cosine_distance(query_vec)
        similarity_expr = (1 - distance).label("similarity")

        stmt = select(Job, similarity_expr).where(Job.embedding.is_not(None))
        stmt = _apply_job_filters(
            stmt,
            company_ids=filters.company_ids,
            location_ids=filters.location_ids,
            sources=filters.sources,
            employment_types=filters.employment_types,
            work_modes=filters.work_modes,
            seniority_levels=filters.seniority_levels,
            departments=filters.departments,
            experience_min=filters.experience_min,
            experience_max=filters.experience_max,
            is_active=filters.is_active,
            details_fetched=filters.details_fetched,
            posted_after=filters.posted_after,
            posted_before=filters.posted_before,
        )
        if view.min_similarity > -1.0:
            stmt = stmt.where((1 - distance) >= view.min_similarity)

        stmt = stmt.order_by(*_get_order_by(filters.sort_by, distance=distance)).offset(effective_skip).limit(effective_limit)
        rows = (await db.execute(stmt)).all()
        items = [SavedSearchJobItem(job=job, similarity=round(float(sim), 4)) for job, sim in rows]
        return SavedSearchResultsResponse(saved_search=view, results=items)

    stmt = _apply_job_filters(
        select(Job),
        keyword_query=filters.query,
        company_ids=filters.company_ids,
        location_ids=filters.location_ids,
        sources=filters.sources,
        employment_types=filters.employment_types,
        work_modes=filters.work_modes,
        seniority_levels=filters.seniority_levels,
        departments=filters.departments,
        experience_min=filters.experience_min,
        experience_max=filters.experience_max,
        is_active=filters.is_active,
        details_fetched=filters.details_fetched,
        posted_after=filters.posted_after,
        posted_before=filters.posted_before,
    )
    stmt = (
        stmt.order_by(*_get_order_by(filters.sort_by))
        .offset(effective_skip)
        .limit(effective_limit)
    )
    jobs = (await db.execute(stmt)).scalars().all()
    items = [SavedSearchJobItem(job=job, similarity=None) for job in jobs]
    return SavedSearchResultsResponse(saved_search=view, results=items)
