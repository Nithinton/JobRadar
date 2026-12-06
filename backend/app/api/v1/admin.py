from datetime import timedelta
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import require_admin
from app.db.base import utc_now
from app.db.session import get_db
from app.models.admin import ScraperConfig, ScraperRun, WorkerHeartbeat
from app.models.company import Company
from app.models.job import Job
from app.models.job_alert import AlertDeliveryLog, JobAlert
from app.models.location import Location
from app.models.saved_search import SavedSearch
from app.models.user import User
from app.models.user_profile import UserProfile
from app.schemas.admin import (
    AdminAlertSummary,
    AdminOverviewResponse,
    AdminStatsRead,
    BatchTriggerRequest,
    ScraperConfigRead,
    ScraperConfigUpdate,
    ScraperRunCreate,
    ScraperRunRead,
    ScraperRunUpdate,
    WorkerHeartbeatIn,
    WorkerHeartbeatRead,
)
from app.schemas.job_alert import AlertDeliveryLogItem, DigestSendNowResponse
from app.services.digest_sender import send_single_alert_digest
from scripts.fix_duplicate_locations import fix_duplicate_locations

router = APIRouter(prefix="/admin", tags=["admin"])

DEFAULT_SCRAPER_SITES: list[tuple[str, str]] = [
    ("ibm", "IBM Careers (India)"),
    ("deloitte", "Deloitte India"),
    ("tcs", "TCS iBegin (India)"),
]


async def ensure_default_scraper_configs(db: AsyncSession) -> list[ScraperConfig]:
    existing = list((await db.execute(select(ScraperConfig).order_by(ScraperConfig.site_key))).scalars().all())
    by_key = {cfg.site_key: cfg for cfg in existing}
    created = False
    for site_key, display_name in DEFAULT_SCRAPER_SITES:
        if site_key not in by_key:
            cfg = ScraperConfig(site_key=site_key, display_name=display_name)
            db.add(cfg)
            by_key[site_key] = cfg
            created = True
    if created:
        await db.commit()
        existing = list((await db.execute(select(ScraperConfig).order_by(ScraperConfig.site_key))).scalars().all())
    return existing


def require_worker_key(x_worker_key: str | None = Header(default=None, alias="X-Worker-Key")) -> None:
    if not x_worker_key or x_worker_key != settings.worker_api_key:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid worker key.")


@router.get("/overview", response_model=AdminOverviewResponse)
async def get_admin_overview(
    runs_limit: int = Query(default=25, ge=1, le=100),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminOverviewResponse:
    scrapers = await ensure_default_scraper_configs(db)
    workers = list(
        (await db.execute(select(WorkerHeartbeat).order_by(WorkerHeartbeat.worker_name))).scalars().all()
    )
    recent_runs = list(
        (await db.execute(select(ScraperRun).order_by(ScraperRun.started_at.desc()).limit(runs_limit)))
        .scalars()
        .all()
    )

    total_jobs = int((await db.execute(select(func.count(Job.id)))).scalar_one() or 0)
    active_jobs = int((await db.execute(select(func.count(Job.id)).where(Job.is_active.is_(True)))).scalar_one() or 0)
    total_companies = int((await db.execute(select(func.count(Company.id)))).scalar_one() or 0)
    total_users = int((await db.execute(select(func.count(User.id)))).scalar_one() or 0)
    active_alerts = int(
        (await db.execute(select(func.count(JobAlert.id)).where(JobAlert.is_active.is_(True)))).scalar_one() or 0
    )
    partial_locations = int(
        (
            await db.execute(
                select(func.count(Location.id)).where(
                    or_(
                        Location.city.is_not(None) & or_(Location.state.is_(None), Location.country.is_(None)),
                        Location.state.is_not(None) & Location.country.is_(None),
                    )
                )
            )
        ).scalar_one()
        or 0
    )

    alert_rows = (
        await db.execute(
            select(JobAlert, SavedSearch, User)
            .join(SavedSearch, SavedSearch.id == JobAlert.saved_search_id)
            .join(User, User.id == JobAlert.user_id)
            .order_by(JobAlert.updated_at.desc())
        )
    ).all()
    log_counts_rows = (
        await db.execute(
            select(AlertDeliveryLog.alert_id, func.count(AlertDeliveryLog.id)).group_by(AlertDeliveryLog.alert_id)
        )
    ).all()
    log_counts = {aid: int(cnt) for aid, cnt in log_counts_rows}

    alerts_summary = [
        AdminAlertSummary(
            id=al.id,
            user_email=u.email,
            username=u.username,
            saved_search_id=ss.id,
            saved_search_name=ss.name,
            days_of_week=list(al.days_of_week or []),
            preferred_time=al.preferred_time,
            timezone=al.timezone,
            max_jobs=al.max_jobs,
            is_active=al.is_active,
            last_sent_at=al.last_sent_at,
            total_sent_jobs=log_counts.get(al.id, 0),
        )
        for al, ss, u in alert_rows
    ]

    return AdminOverviewResponse(
        stats=AdminStatsRead(
            total_jobs=total_jobs,
            active_jobs=active_jobs,
            total_companies=total_companies,
            total_users=total_users,
            active_alerts=active_alerts,
            partial_locations=partial_locations,
            smtp_configured=bool(settings.smtp_host and settings.smtp_user and settings.smtp_password),
        ),
        workers=workers,
        scrapers=scrapers,
        recent_runs=recent_runs,
        alerts=alerts_summary,
    )


@router.patch("/scrapers/{site_key}", response_model=ScraperConfigRead)
async def update_scraper_config(
    site_key: str,
    payload: ScraperConfigUpdate,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ScraperConfig:
    await ensure_default_scraper_configs(db)
    cfg = (await db.execute(select(ScraperConfig).where(ScraperConfig.site_key == site_key))).scalar_one_or_none()
    if not cfg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scraper config not found.")

    if payload.is_enabled is not None:
        cfg.is_enabled = payload.is_enabled
    if payload.interval_hours is not None:
        cfg.interval_hours = payload.interval_hours
    if payload.query is not None:
        cfg.query = payload.query
    cfg.max_pages = payload.max_pages

    await db.commit()
    await db.refresh(cfg)
    return cfg


@router.post("/scrapers/{site_key}/trigger", response_model=ScraperConfigRead)
async def trigger_scraper_now(
    site_key: str,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ScraperConfig:
    await ensure_default_scraper_configs(db)
    cfg = (await db.execute(select(ScraperConfig).where(ScraperConfig.site_key == site_key))).scalar_one_or_none()
    if not cfg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scraper config not found.")

    cfg.trigger_requested = True
    await db.commit()
    await db.refresh(cfg)
    return cfg


@router.post("/scrapers/trigger-batch", response_model=list[ScraperConfigRead])
async def trigger_scrapers_batch(
    payload: BatchTriggerRequest,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[ScraperConfig]:
    await ensure_default_scraper_configs(db)
    await db.execute(
        update(ScraperConfig)
        .where(ScraperConfig.site_key.in_(payload.site_keys))
        .values(trigger_requested=True)
    )
    await db.commit()
    return list(
        (
            await db.execute(
                select(ScraperConfig).where(ScraperConfig.site_key.in_(payload.site_keys)).order_by(ScraperConfig.site_key)
            )
        )
        .scalars()
        .all()
    )


@router.post("/runs/stop-all")
async def stop_all_running_runs(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    hb = await db.get(WorkerHeartbeat, "scraper_worker")
    worker_alive = hb is not None and (utc_now() - hb.last_heartbeat_at) <= timedelta(minutes=2)

    if worker_alive:
        res = await db.execute(
            update(ScraperRun).where(ScraperRun.status == "RUNNING").values(stop_requested=True)
        )
    else:
        res = await db.execute(
            update(ScraperRun)
            .where(ScraperRun.status == "RUNNING")
            .values(
                stop_requested=True,
                status="STOPPED",
                eta_seconds=0,
                finished_at=utc_now(),
                error_message="Force-stopped (scraper worker offline)",
            )
        )
    await db.commit()
    return {"stop_requested_count": res.rowcount or 0}


@router.post("/runs/{run_id}/stop", response_model=ScraperRunRead)
async def request_stop_run(
    run_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ScraperRun:
    run = await db.get(ScraperRun, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scraper run not found.")

    hb = await db.get(WorkerHeartbeat, "scraper_worker")
    worker_alive = hb is not None and (utc_now() - hb.last_heartbeat_at) <= timedelta(minutes=2)

    if run.stop_requested or not worker_alive:
        run.stop_requested = True
        run.status = "STOPPED"
        run.eta_seconds = 0
        run.finished_at = utc_now()
        if not run.error_message:
            run.error_message = "Stopped from Admin Dashboard"
    else:
        run.stop_requested = True

    await db.commit()
    await db.refresh(run)
    return run


@router.post("/maintenance/fix-locations")
async def run_fix_locations_maintenance(_: User = Depends(require_admin)) -> dict[str, int]:
    return await fix_duplicate_locations()


@router.get("/alerts/{alert_id}/logs", response_model=list[AlertDeliveryLogItem])
async def get_admin_alert_logs(
    alert_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[AlertDeliveryLogItem]:
    stmt = (
        select(AlertDeliveryLog, JobAlert, SavedSearch, Job)
        .join(JobAlert, JobAlert.id == AlertDeliveryLog.alert_id)
        .join(SavedSearch, SavedSearch.id == JobAlert.saved_search_id)
        .join(Job, Job.id == AlertDeliveryLog.job_id)
        .where(AlertDeliveryLog.alert_id == alert_id)
        .order_by(AlertDeliveryLog.sent_at.desc())
        .limit(100)
    )
    rows = (await db.execute(stmt)).all()
    return [
        AlertDeliveryLogItem(
            id=log.id,
            alert_id=al.id,
            saved_search_id=ss.id,
            saved_search_name=ss.name,
            job_id=job.id,
            job_title=job.title,
            job_url=job.url,
            work_mode=job.work_mode.value if hasattr(job.work_mode, "value") else str(job.work_mode),
            sent_at=log.sent_at,
        )
        for log, al, ss, job in rows
    ]


@router.post("/alerts/{alert_id}/retrigger", response_model=DigestSendNowResponse)
async def retrigger_alert_digest(
    alert_id: uuid.UUID,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> DigestSendNowResponse:
    alert = await db.get(JobAlert, alert_id)
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job alert not found.")
    view = await db.get(SavedSearch, alert.saved_search_id)
    user = await db.get(User, alert.user_id)
    if not view or not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert owner or saved view not found.")
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one_or_none()

    res = await send_single_alert_digest(db, alert, view, user, profile)
    return DigestSendNowResponse(**res)


# --- Background Worker / Scraper Telemetry Endpoints ---


@router.post("/telemetry/heartbeat", response_model=WorkerHeartbeatRead)
async def upsert_worker_heartbeat(
    payload: WorkerHeartbeatIn,
    _: None = Depends(require_worker_key),
    db: AsyncSession = Depends(get_db),
) -> WorkerHeartbeat:
    hb = await db.get(WorkerHeartbeat, payload.worker_name)
    now = utc_now()
    if hb:
        hb.status = payload.status
        hb.current_task = payload.current_task
        hb.last_error = payload.last_error
        hb.meta = payload.meta
        hb.last_heartbeat_at = now
    else:
        hb = WorkerHeartbeat(
            worker_name=payload.worker_name,
            status=payload.status,
            current_task=payload.current_task,
            last_error=payload.last_error,
            meta=payload.meta,
            last_heartbeat_at=now,
        )
        db.add(hb)
    await db.commit()
    await db.refresh(hb)
    return hb


@router.get("/telemetry/configs", response_model=list[ScraperConfigRead])
async def list_telemetry_configs(
    _: None = Depends(require_worker_key),
    db: AsyncSession = Depends(get_db),
) -> list[ScraperConfig]:
    return await ensure_default_scraper_configs(db)


@router.post("/telemetry/configs/{site_key}/consume-trigger", response_model=ScraperConfigRead)
async def consume_scraper_trigger(
    site_key: str,
    _: None = Depends(require_worker_key),
    db: AsyncSession = Depends(get_db),
) -> ScraperConfig:
    cfg = (await db.execute(select(ScraperConfig).where(ScraperConfig.site_key == site_key))).scalar_one_or_none()
    if not cfg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scraper config not found.")
    cfg.trigger_requested = False
    cfg.last_run_at = utc_now()
    await db.commit()
    await db.refresh(cfg)
    return cfg


@router.post("/telemetry/runs", response_model=ScraperRunRead, status_code=status.HTTP_201_CREATED)
async def create_telemetry_run(
    payload: ScraperRunCreate,
    _: None = Depends(require_worker_key),
    db: AsyncSession = Depends(get_db),
) -> ScraperRun:
    run = ScraperRun(
        site_key=payload.site_key,
        source_name=payload.source_name,
        status="RUNNING",
        triggered_by=payload.triggered_by,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


@router.patch("/telemetry/runs/{run_id}", response_model=ScraperRunRead)
async def update_telemetry_run(
    run_id: uuid.UUID,
    payload: ScraperRunUpdate,
    _: None = Depends(require_worker_key),
    db: AsyncSession = Depends(get_db),
) -> ScraperRun:
    run = await db.get(ScraperRun, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scraper run not found.")

    for field in (
        "status",
        "total_listed",
        "pending_count",
        "skipped_existing",
        "processed_new",
        "skipped_closed",
        "skipped_by_user",
        "failed_count",
        "deactivated_count",
        "eta_seconds",
        "error_message",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(run, field, val)
    if payload.error_logs is not None:
        run.error_logs = payload.error_logs
    if payload.finished:
        run.finished_at = utc_now()

    await db.commit()
    await db.refresh(run)
    return run


@router.post("/telemetry/cleanup-orphans")
async def cleanup_orphaned_runs(
    _: None = Depends(require_worker_key),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    """Mark leftover RUNNING runs as STOPPED when scraper_worker boots fresh."""
    res = await db.execute(
        update(ScraperRun)
        .where(ScraperRun.status == "RUNNING")
        .values(
            status="STOPPED",
            eta_seconds=0,
            finished_at=utc_now(),
            error_message="Worker restarted; previous run interrupted",
        )
    )
    await db.commit()
    return {"cleaned_orphans": res.rowcount or 0}
