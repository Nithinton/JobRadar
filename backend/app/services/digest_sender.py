import html
import json
import logging
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.base import utc_now
from app.models.enums import DayOfWeek
from app.models.job import Job
from app.models.job_alert import AlertDeliveryLog, JobAlert
from app.models.saved_search import SavedSearch
from app.models.user import User
from app.models.user_job_state import UserJobState
from app.models.user_profile import UserProfile
from app.schemas.job import JobFilterParams

logger = logging.getLogger(__name__)

WEEKDAY_MAP = {
    0: DayOfWeek.MON,
    1: DayOfWeek.TUE,
    2: DayOfWeek.WED,
    3: DayOfWeek.THU,
    4: DayOfWeek.FRI,
    5: DayOfWeek.SAT,
    6: DayOfWeek.SUN,
}


def is_alert_due(alert: JobAlert, now_utc: datetime | None = None) -> bool:
    """Return True if the alert's scheduled time/day has arrived and it wasn't already sent today."""
    if not alert.is_active:
        return False

    now = now_utc or utc_now()
    try:
        tz = ZoneInfo(alert.timezone)
    except ZoneInfoNotFoundError:
        tz = timezone.utc

    local_now = now.astimezone(tz)
    if alert.last_sent_at is not None:
        local_last = alert.last_sent_at.astimezone(tz)
        if local_last.date() == local_now.date():
            return False

    today_code = WEEKDAY_MAP[local_now.weekday()].value
    if not alert.days_of_week or today_code not in alert.days_of_week:
        return False

    try:
        hour_str, min_str = alert.preferred_time.split(":")
        scheduled_minutes = int(hour_str) * 60 + int(min_str)
    except ValueError:
        scheduled_minutes = 9 * 60

    current_minutes = local_now.hour * 60 + local_now.minute
    return current_minutes >= scheduled_minutes


_QA_TEST_TITLE_RE = re.compile(
    r"\b(?:quality\s+engineer|test\s+engineer|qa\s+engineer|sdet|manual\s+test|automation\s+tester)\b",
    re.IGNORECASE,
)


def _wants_qa_role(profile: UserProfile | None, saved_search: SavedSearch) -> bool:
    terms = " ".join([*(profile.target_roles if profile else []), saved_search.name or ""]).lower()
    return any(k in terms for k in ("qa", "quality", "test", "sdet"))


async def filter_relevant_jobs_with_ai(
    jobs: list[Job],
    profile: UserProfile | None,
    saved_search: SavedSearch,
    max_jobs: int,
) -> list[Job]:
    """Use local Ollama to verify candidate jobs match the user's onboarded profile before alerting."""
    if not jobs:
        return []

    if not _wants_qa_role(profile, saved_search):
        jobs = [j for j in jobs if not _QA_TEST_TITLE_RE.search(j.title or "")]
        if not jobs:
            return []

    if not settings.digest_ai_filter_enabled:
        return jobs[:max_jobs]

    if profile is None or not profile.onboarding_completed:
        return jobs[:max_jobs]

    profile_context = {
        "target_roles": profile.target_roles,
        "skills": profile.skills,
        "experience_years": profile.experience_years,
        "preferred_work_modes": [m.value if hasattr(m, "value") else str(m) for m in (profile.preferred_work_modes or [])],
        "summary": profile.summary or "",
        "saved_view_name": saved_search.name,
    }
    candidates = [
        {
            "id": str(job.id),
            "title": job.title,
            "work_mode": job.work_mode.value if hasattr(job.work_mode, "value") else str(job.work_mode),
            "seniority_level": (
                job.seniority_level.value if hasattr(job.seniority_level, "value") else str(job.seniority_level)
            ),
            "experience_min": job.experience_min,
            "experience_max": job.experience_max,
            "department": job.department,
            "snippet": (job.description or "")[:300],
        }
        for job in jobs
    ]

    prompt = (
        "You are a strict job-matching assistant. Given the user's onboarded career profile and a list of recent "
        "unapplied candidate jobs, return ONLY the IDs of jobs whose core role directly matches the user's "
        "target_roles, skills, and experience level (in best-match order, up to "
        f"{max_jobs} jobs).\n"
        "STRICT EXCLUSION RULES:\n"
        "- Reject QA / Quality Engineer / Test Engineer / Automation Testing / SDET / Support / Recruiter / Sales "
        "roles unless the user explicitly listed them in target_roles.\n"
        "- Reject mismatched seniority (e.g. 10+ years or Principal/Director for a mid/junior profile).\n"
        "- NEVER pad the list to reach max_jobs: if only 1 or 2 jobs truly match, return only those 1 or 2 IDs.\n\n"
        f"USER_PROFILE:\n{json.dumps(profile_context)}\n\n"
        f"CANDIDATE_JOBS:\n{json.dumps(candidates)}\n\n"
        'Return strictly JSON: {"relevant_job_ids": ["..."]}'
    )

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json={
                    "model": settings.ollama_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.0},
                },
            )
            resp.raise_for_status()
            content = resp.json().get("message", {}).get("content", "{}")
            parsed = json.loads(content)
            relevant_ids = [str(jid) for jid in parsed.get("relevant_job_ids", [])]
    except Exception as exc:
        logger.warning("AI digest relevance check unavailable (%s); using vector-ranked fallback.", exc)
        return jobs[:max_jobs]

    by_id = {str(job.id): job for job in jobs}
    selected = [by_id[jid] for jid in relevant_ids if jid in by_id]
    return selected[:max_jobs]


async def select_digest_jobs(
    db: AsyncSession,
    alert: JobAlert,
    saved_search: SavedSearch,
    profile: UserProfile | None,
) -> tuple[list[Job], int]:
    """Select top recent, unseen, unapplied, AI-verified jobs matching the saved view and profile."""
    from app.api.v1.jobs import _apply_job_filters

    filters = JobFilterParams.model_validate(saved_search.filters)

    sent_subq = select(AlertDeliveryLog.job_id).where(AlertDeliveryLog.alert_id == alert.id)
    excluded_state_subq = select(UserJobState.job_id).where(
        UserJobState.user_id == alert.user_id,
        or_(UserJobState.is_hidden.is_(True), UserJobState.is_applied.is_(True)),
    )

    effective_posted_after = filters.posted_after
    if effective_posted_after is None and settings.digest_recency_days > 0:
        effective_posted_after = utc_now() - timedelta(days=settings.digest_recency_days)

    base_stmt = select(Job).where(
        Job.is_active.is_(True),
        Job.id.notin_(sent_subq),
        Job.id.notin_(excluded_state_subq),
    )
    base_stmt = _apply_job_filters(
        base_stmt,
        keyword_query=None if saved_search.is_semantic else filters.query,
        company_ids=filters.company_ids,
        location_ids=filters.location_ids,
        sources=filters.sources,
        employment_types=filters.employment_types,
        work_modes=filters.work_modes,
        seniority_levels=filters.seniority_levels,
        departments=filters.departments,
        experience_min=filters.experience_min,
        experience_max=filters.experience_max,
        is_active=True,
        details_fetched=filters.details_fetched,
        posted_after=effective_posted_after,
        posted_before=filters.posted_before,
    )

    rank_vec = None
    if profile is not None and profile.profile_embedding is not None:
        rank_vec = profile.profile_embedding
    elif saved_search.embedding is not None:
        rank_vec = saved_search.embedding

    candidate_limit = max(alert.max_jobs * 5, 25)

    if rank_vec is not None:
        max_distance = max(0.0, 1.0 - settings.digest_min_similarity)
        ranked_base = base_stmt.where(
            Job.embedding.is_not(None),
            Job.embedding.cosine_distance(rank_vec) <= max_distance,
        )
        count_stmt = select(func.count()).select_from(ranked_base.subquery())
        total_new = int((await db.execute(count_stmt)).scalar_one() or 0)
        if total_new == 0:
            return ([], 0)

        ordered_stmt = ranked_base.order_by(
            Job.embedding.cosine_distance(rank_vec).asc(),
            Job.posted_at.desc().nulls_last(),
        ).limit(candidate_limit)
    else:
        count_stmt = select(func.count()).select_from(base_stmt.subquery())
        total_new = int((await db.execute(count_stmt)).scalar_one() or 0)
        if total_new == 0:
            return ([], 0)

        ordered_stmt = base_stmt.order_by(Job.posted_at.desc().nulls_last(), Job.created_at.desc()).limit(
            candidate_limit
        )

    candidates = list((await db.execute(ordered_stmt)).scalars().all())
    if not candidates:
        return ([], 0)

    verified = await filter_relevant_jobs_with_ai(candidates, profile, saved_search, alert.max_jobs)
    if not verified:
        return ([], 0)

    return (verified, max(total_new, len(verified)))


def render_digest_email(
    username: str,
    view_name: str,
    jobs: list[Job],
    total_new: int,
    show_more_url: str,
) -> tuple[str, str]:
    """Build plain-text and HTML digest email bodies with a Show More link."""
    lines = [f"Hi {username},", "", f"Here are {len(jobs)} new top matches for '{view_name}':", ""]
    html_items: list[str] = []

    for job in jobs:
        safe_title = html.escape(job.title)
        safe_url = html.escape(job.url, quote=True)
        safe_mode = html.escape(job.work_mode.value)
        safe_dept = html.escape(job.department or job.source)
        lines.append(f"- {job.title} ({job.work_mode.value}) -> {job.url}")
        html_items.append(
            f"<li style='margin-bottom:12px;'>"
            f"<a href='{safe_url}' style='font-weight:600;color:#0f172a;text-decoration:none;'>{safe_title}</a>"
            f"<div style='font-size:12px;color:#64748b;'>{safe_mode} · {safe_dept}</div>"
            f"</li>"
        )

    if total_new > len(jobs):
        lines.append(f"\n+{total_new - len(jobs)} more matches. Show more: {show_more_url}")
    else:
        lines.append(f"\nView in JobRadar: {show_more_url}")

    safe_view = html.escape(view_name)
    safe_show_more = html.escape(show_more_url, quote=True)
    extra_html = (
        f"<p style='font-size:13px;color:#475569;'>+{total_new - len(jobs)} more matching jobs waiting in your view.</p>"
        if total_new > len(jobs)
        else ""
    )
    html_body = (
        f"<div style='font-family:Arial,sans-serif;max-width:560px;margin:0 auto;color:#0f172a;'>"
        f"<h2 style='margin-bottom:4px;'>JobRadar Digest: {safe_view}</h2>"
        f"<p style='color:#64748b;font-size:13px;'>Top {len(jobs)} new roles matched to your profile</p>"
        f"<ul style='padding-left:18px;'>{''.join(html_items)}</ul>"
        f"{extra_html}"
        f"<a href='{safe_show_more}' style='display:inline-block;margin-top:12px;padding:10px 18px;"
        f"background:#0f172a;color:#ffffff;border-radius:10px;text-decoration:none;font-size:13px;font-weight:600;'>"
        f"Show More in JobRadar</a>"
        f"</div>"
    )
    return ("\n".join(lines), html_body)


def _send_smtp_email(to_email: str, subject: str, text_body: str, html_body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email or settings.smtp_user or "alerts@jobradar.local"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if settings.smtp_port == 465 and not settings.smtp_use_tls:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


async def send_single_alert_digest(
    db: AsyncSession,
    alert: JobAlert,
    saved_search: SavedSearch,
    user: User,
    profile: UserProfile | None,
) -> dict:
    """Select relevant unapplied jobs for one alert, send email (or dry-run), and log delivery."""
    jobs, total_new = await select_digest_jobs(db, alert, saved_search, profile)
    if not jobs:
        return {
            "sent_jobs": 0,
            "dry_run": not bool(settings.smtp_host and settings.smtp_user and settings.smtp_password),
            "message": "No new relevant, unapplied recent jobs matched this alert.",
            "jobs": [],
        }

    show_more_url = f"{settings.frontend_url.rstrip('/')}/?view={saved_search.id}"
    text_body, html_body = render_digest_email(
        username=user.username,
        view_name=saved_search.name,
        jobs=jobs,
        total_new=total_new,
        show_more_url=show_more_url,
    )
    subject = f"JobRadar Digest: {len(jobs)} new matches for {saved_search.name}"
    smtp_ready = bool(settings.smtp_host and settings.smtp_user and settings.smtp_password)

    if smtp_ready:
        _send_smtp_email(user.email, subject, text_body, html_body)
    else:
        logger.info("[DRY-RUN DIGEST] To=%s | Subject=%s | Jobs=%d", user.email, subject, len(jobs))

    for job in jobs:
        db.add(AlertDeliveryLog(alert_id=alert.id, job_id=job.id))
    alert.last_sent_at = utc_now()
    await db.commit()

    return {
        "sent_jobs": len(jobs),
        "dry_run": not smtp_ready,
        "message": (
            f"Sent {len(jobs)} jobs to {user.email}."
            if smtp_ready
            else f"Dry-run logged {len(jobs)} jobs (configure SMTP_USER & SMTP_PASSWORD in .env for live email)."
        ),
        "jobs": jobs,
    }


async def run_due_digests(db: AsyncSession, force: bool = False) -> dict[str, int]:
    """Process all due scheduled digest alerts, send emails, and record AlertDeliveryLog."""
    stmt = (
        select(JobAlert, SavedSearch, User, UserProfile)
        .join(SavedSearch, SavedSearch.id == JobAlert.saved_search_id)
        .join(User, User.id == JobAlert.user_id)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(JobAlert.is_active.is_(True), User.is_active.is_(True))
    )
    rows = (await db.execute(stmt)).all()

    sent_alerts = 0
    sent_jobs_total = 0
    skipped_empty = 0

    for alert, saved_search, user, profile in rows:
        if not force and not is_alert_due(alert):
            continue

        result = await send_single_alert_digest(db, alert, saved_search, user, profile)
        if result["sent_jobs"] == 0:
            skipped_empty += 1
            continue

        sent_alerts += 1
        sent_jobs_total += result["sent_jobs"]

    return {"sent_alerts": sent_alerts, "sent_jobs": sent_jobs_total, "skipped_empty": skipped_empty}
