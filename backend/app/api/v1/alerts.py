import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.job import Job
from app.models.job_alert import AlertDeliveryLog, JobAlert
from app.models.saved_search import SavedSearch
from app.models.user import User
from app.models.user_profile import UserProfile
from app.schemas.job_alert import (
    AlertDeliveryLogItem,
    DigestPreviewResponse,
    DigestSendNowResponse,
    JobAlertRead,
    JobAlertUpsert,
)
from app.services.digest_sender import select_digest_jobs, send_single_alert_digest

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("/", response_model=list[JobAlertRead])
async def list_my_alerts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[JobAlert]:
    stmt = select(JobAlert).where(JobAlert.user_id == current_user.id).order_by(JobAlert.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


@router.get("/logs", response_model=list[AlertDeliveryLogItem])
async def list_my_alert_logs(
    alert_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AlertDeliveryLogItem]:
    """Return recent digest delivery logs for the current user."""
    stmt = (
        select(AlertDeliveryLog, JobAlert, SavedSearch, Job)
        .join(JobAlert, JobAlert.id == AlertDeliveryLog.alert_id)
        .join(SavedSearch, SavedSearch.id == JobAlert.saved_search_id)
        .join(Job, Job.id == AlertDeliveryLog.job_id)
        .where(JobAlert.user_id == current_user.id)
    )
    if alert_id is not None:
        stmt = stmt.where(AlertDeliveryLog.alert_id == alert_id)

    stmt = stmt.order_by(AlertDeliveryLog.sent_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).all()
    return [
        AlertDeliveryLogItem(
            id=log.id,
            alert_id=alert.id,
            saved_search_id=saved_search.id,
            saved_search_name=saved_search.name,
            job_id=job.id,
            job_title=job.title,
            job_url=job.url,
            work_mode=job.work_mode.value if hasattr(job.work_mode, "value") else str(job.work_mode),
            sent_at=log.sent_at,
        )
        for log, alert, saved_search, job in rows
    ]


@router.put("/", response_model=JobAlertRead)
async def upsert_my_alert(
    payload: JobAlertUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobAlert:
    """Create or update a scheduled Daily/Weekly digest alert for a saved search view."""
    view_stmt = select(SavedSearch).where(
        SavedSearch.id == payload.saved_search_id,
        SavedSearch.user_id == current_user.id,
    )
    view = (await db.execute(view_stmt)).scalar_one_or_none()
    if not view:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved search view not found.")

    alert_stmt = select(JobAlert).where(
        JobAlert.user_id == current_user.id,
        JobAlert.saved_search_id == payload.saved_search_id,
    )
    alert = (await db.execute(alert_stmt)).scalar_one_or_none()

    day_codes = [d.value for d in payload.days_of_week]

    if alert:
        alert.days_of_week = day_codes
        alert.preferred_time = payload.preferred_time
        alert.timezone = payload.timezone
        alert.max_jobs = payload.max_jobs
        alert.is_active = payload.is_active
    else:
        alert = JobAlert(
            user_id=current_user.id,
            saved_search_id=payload.saved_search_id,
            days_of_week=day_codes,
            preferred_time=payload.preferred_time,
            timezone=payload.timezone,
            max_jobs=payload.max_jobs,
            is_active=payload.is_active,
        )
        db.add(alert)

    await db.commit()
    await db.refresh(alert)
    return alert


@router.delete("/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_alert(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    stmt = select(JobAlert).where(JobAlert.id == alert_id, JobAlert.user_id == current_user.id)
    alert = (await db.execute(stmt)).scalar_one_or_none()
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job alert not found.")
    await db.delete(alert)
    await db.commit()


@router.post("/{alert_id}/preview", response_model=DigestPreviewResponse)
async def preview_alert_digest(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DigestPreviewResponse:
    """Preview the top 3-6 unseen jobs that would be included in the next scheduled digest."""
    stmt = select(JobAlert).where(JobAlert.id == alert_id, JobAlert.user_id == current_user.id)
    alert = (await db.execute(stmt)).scalar_one_or_none()
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job alert not found.")

    view = await db.get(SavedSearch, alert.saved_search_id)
    if not view:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked saved view not found.")

    profile_stmt = select(UserProfile).where(UserProfile.user_id == current_user.id)
    profile = (await db.execute(profile_stmt)).scalar_one_or_none()

    jobs, total_new = await select_digest_jobs(db, alert, view, profile)
    return DigestPreviewResponse(
        alert=alert,
        jobs=jobs,
        total_new_matches=total_new,
        show_more_url=f"/?view={view.id}",
    )


@router.post("/{alert_id}/send-now", response_model=DigestSendNowResponse)
async def send_alert_now(
    alert_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DigestSendNowResponse:
    """Manually retrigger a scheduled digest alert immediately."""
    stmt = select(JobAlert).where(JobAlert.id == alert_id, JobAlert.user_id == current_user.id)
    alert = (await db.execute(stmt)).scalar_one_or_none()
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job alert not found.")

    view = await db.get(SavedSearch, alert.saved_search_id)
    if not view:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked saved view not found.")

    profile_stmt = select(UserProfile).where(UserProfile.user_id == current_user.id)
    profile = (await db.execute(profile_stmt)).scalar_one_or_none()

    res = await send_single_alert_digest(db, alert, view, current_user, profile)
    return DigestSendNowResponse(**res)
