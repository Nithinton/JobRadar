import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.job import Job
from app.models.user import User
from app.models.user_job_state import UserJobState
from app.schemas.user_job_state import (
    UserJobStateIds,
    UserJobStateRead,
    UserJobStateUpsert,
    UserJobStateWithJob,
)

router = APIRouter(prefix="/job-states", tags=["job-states"])


@router.get("/ids", response_model=UserJobStateIds)
async def get_user_job_state_ids(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserJobStateIds:
    """Return saved, applied, and hidden job IDs for the current user."""
    stmt = select(
        UserJobState.job_id,
        UserJobState.is_saved,
        UserJobState.is_applied,
        UserJobState.is_hidden,
    ).where(UserJobState.user_id == current_user.id)
    rows = (await db.execute(stmt)).all()

    saved_ids: list[uuid.UUID] = []
    applied_ids: list[uuid.UUID] = []
    hidden_ids: list[uuid.UUID] = []
    for job_id, is_saved, is_applied, is_hidden in rows:
        if is_saved:
            saved_ids.append(job_id)
        if is_applied:
            applied_ids.append(job_id)
        if is_hidden:
            hidden_ids.append(job_id)

    return UserJobStateIds(saved_ids=saved_ids, applied_ids=applied_ids, hidden_ids=hidden_ids)


@router.get("/", response_model=list[UserJobStateWithJob])
async def list_user_job_states(
    is_saved: bool | None = Query(default=None),
    is_applied: bool | None = Query(default=None),
    is_hidden: bool | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UserJobStateWithJob]:
    """List jobs and their per-user state flags (Save later, Applied, Hidden)."""
    stmt = (
        select(UserJobState, Job)
        .join(Job, Job.id == UserJobState.job_id)
        .where(UserJobState.user_id == current_user.id)
    )
    if is_saved is not None:
        stmt = stmt.where(UserJobState.is_saved == is_saved)
    if is_applied is not None:
        stmt = stmt.where(UserJobState.is_applied == is_applied)
    if is_hidden is not None:
        stmt = stmt.where(UserJobState.is_hidden == is_hidden)

    stmt = stmt.order_by(UserJobState.updated_at.desc()).offset(skip).limit(limit)
    rows = (await db.execute(stmt)).all()
    return [UserJobStateWithJob(state=state, job=job) for state, job in rows]


@router.put("/{job_id}", response_model=UserJobStateRead)
async def upsert_user_job_state(
    job_id: uuid.UUID,
    payload: UserJobStateUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserJobState:
    """Create or update Save later / Applied / Hidden flags for a job."""
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    stmt = select(UserJobState).where(
        UserJobState.user_id == current_user.id,
        UserJobState.job_id == job_id,
    )
    state = (await db.execute(stmt)).scalar_one_or_none()

    if state:
        for field, value in payload.model_dump(exclude_unset=True).items():
            if value is not None:
                setattr(state, field, value)
    else:
        state = UserJobState(
            user_id=current_user.id,
            job_id=job_id,
            is_saved=bool(payload.is_saved),
            is_applied=bool(payload.is_applied),
            is_hidden=bool(payload.is_hidden),
        )
        db.add(state)

    await db.commit()
    await db.refresh(state)
    return state
