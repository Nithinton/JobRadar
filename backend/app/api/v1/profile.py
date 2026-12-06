import asyncio
import json

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.embedder import embed_query
from app.core.security import get_current_user
from app.db.session import get_db
from app.models.enums import WorkMode
from app.models.user import User
from app.models.user_profile import UserProfile
from app.schemas.user_profile import (
    ResumeParseRequest,
    ResumeParseResponse,
    UserProfileRead,
    UserProfileUpsert,
)

router = APIRouter(prefix="/profile", tags=["profile"])


def build_profile_embedding_text(payload: UserProfileUpsert) -> str | None:
    parts: list[str] = []
    if payload.target_roles:
        parts.append(f"Target Roles: {', '.join(payload.target_roles)}")
    if payload.skills:
        parts.append(f"Skills: {', '.join(payload.skills)}")
    if payload.experience_years is not None:
        parts.append(f"Experience: {payload.experience_years} years")
    if payload.preferred_work_modes:
        parts.append(f"Work Mode: {', '.join(m.value for m in payload.preferred_work_modes)}")
    if payload.summary and payload.summary.strip():
        parts.append(f"Summary: {payload.summary.strip()}")
    return "\n".join(parts) if parts else None


@router.get("/", response_model=UserProfileRead | None)
async def get_my_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfile | None:
    """Return the current user's career profile, or null if not yet onboarded."""
    stmt = select(UserProfile).where(UserProfile.user_id == current_user.id)
    return (await db.execute(stmt)).scalar_one_or_none()


@router.put("/", response_model=UserProfileRead)
async def upsert_my_profile(
    payload: UserProfileUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfile:
    """Create or update the current user's career profile and compute its 768-dim embedding."""
    text_for_embedding = build_profile_embedding_text(payload)
    embedding = await asyncio.to_thread(embed_query, text_for_embedding) if text_for_embedding else None

    stmt = select(UserProfile).where(UserProfile.user_id == current_user.id)
    profile = (await db.execute(stmt)).scalar_one_or_none()

    cleaned_roles = [r.strip() for r in payload.target_roles if r.strip()]
    cleaned_skills = [s.strip() for s in payload.skills if s.strip()]
    mode_values = [m.value for m in payload.preferred_work_modes]
    loc_values = [str(loc_id) for loc_id in payload.preferred_location_ids]
    cleaned_summary = payload.summary.strip() if payload.summary and payload.summary.strip() else None

    if profile:
        profile.target_roles = cleaned_roles
        profile.skills = cleaned_skills
        profile.experience_years = payload.experience_years
        profile.preferred_work_modes = mode_values
        profile.preferred_location_ids = loc_values
        profile.summary = cleaned_summary
        profile.profile_embedding = embedding
        profile.onboarding_completed = True
    else:
        profile = UserProfile(
            user_id=current_user.id,
            target_roles=cleaned_roles,
            skills=cleaned_skills,
            experience_years=payload.experience_years,
            preferred_work_modes=mode_values,
            preferred_location_ids=loc_values,
            summary=cleaned_summary,
            profile_embedding=embedding,
            onboarding_completed=True,
        )
        db.add(profile)

    await db.commit()
    await db.refresh(profile)
    return profile


@router.post("/parse-resume", response_model=ResumeParseResponse)
async def parse_resume_to_profile(
    payload: ResumeParseRequest,
    current_user: User = Depends(get_current_user),
) -> ResumeParseResponse:
    """Extract target roles, skills, experience years, work modes, and summary from pasted resume text."""
    prompt = (
        "Extract career onboarding profile fields from this resume text into strict JSON:\n"
        "{\n"
        '  "target_roles": ["up to 4 concise job titles"],\n'
        '  "skills": ["up to 12 key technical skills"],\n'
        '  "experience_years": integer or null,\n'
        '  "preferred_work_modes": ["REMOTE" | "HYBRID" | "ONSITE"],\n'
        '  "summary": "concise 1-2 sentence professional summary"\n'
        "}\n\n"
        f"RESUME:\n{payload.resume_text[:8000]}"
    )

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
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
            data = json.loads(content)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Local AI resume parser unavailable: {exc}",
        ) from exc

    valid_modes = {m.value for m in WorkMode}
    raw_modes = data.get("preferred_work_modes") or []
    parsed_modes = [WorkMode(m) for m in raw_modes if isinstance(m, str) and m.upper() in valid_modes]

    exp_val = data.get("experience_years")
    if isinstance(exp_val, (int, float)) and not isinstance(exp_val, bool):
        exp_int = max(0, min(60, int(round(exp_val))))
    else:
        exp_int = None

    return ResumeParseResponse(
        target_roles=[str(r).strip() for r in (data.get("target_roles") or []) if str(r).strip()][:5],
        skills=[str(s).strip() for s in (data.get("skills") or []) if str(s).strip()][:15],
        experience_years=exp_int,
        preferred_work_modes=parsed_modes,
        summary=str(data.get("summary")).strip() if data.get("summary") else None,
    )
