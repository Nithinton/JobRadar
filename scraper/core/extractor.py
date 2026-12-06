import json
import logging
import re

import httpx

from core.models import EmploymentType, ExtractedJobData, ExtractedLocation, RawJobDetail, SeniorityLevel, WorkMode

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a strict data extraction engine. Extract ONLY structured metadata from the job posting into JSON matching this exact schema:
{
  "title": "string",
  "employment_type": "FULL_TIME | PART_TIME | CONTRACT | INTERNSHIP | FREELANCE | TEMPORARY | PERMANENT | OTHER | UNKNOWN",
  "experience_min": integer or null,
  "experience_max": integer or null,
  "posted_at": "ISO-8601 datetime string or null",
  "seniority_level": "INTERN | ENTRY_LEVEL | JUNIOR | MID_LEVEL | SENIOR | LEAD | MANAGER | DIRECTOR | EXECUTIVE | UNKNOWN",
  "department": "string or null",
  "work_mode": "REMOTE | HYBRID | ONSITE | UNKNOWN",
  "location": {
    "country": "string or null",
    "state": "string or null",
    "city": "string or null"
  }
}
Rules:
- Do NOT include a "description" field.
- Map employment_type strictly to the enum (e.g., "Regular" -> "FULL_TIME").
- Map work_mode strictly to REMOTE, HYBRID, ONSITE, or UNKNOWN.
- Infer seniority_level from BOTH the title and years of experience (e.g. 10+ years is SENIOR or LEAD, never MID_LEVEL).
- Extract experience_min and experience_max (in years) from phrases like "Years of Experience: 18 - 20", "3 - 5 years", or "13+ years".
- If Title Hint packs multiple fields separated by "|" or "-" (e.g. "T&T | Cyber: ES | Deputy Manager | Cloud Security Architect | Pune" or "T&T- HC- WT- Instructional Design- Consultant- Mumbai"), set `title` to ONLY the clean role title, and map any embedded practice/business unit to `department` and rank to `seniority_level`.
- Never set `department` to a legal entity name like "Deloitte Touche Tohmatsu India LLP"; use the practice/team name (e.g. "SAP", "ET&P", "Cybersecurity", "Regulatory & Financial Risk").
- If multiple cities or states are listed (e.g. "GURGAON, NOIDA, New Delhi"), output ONLY the primary/first city in `location.city` and its single state in `location.state` (never a comma-separated list).
- Return ONLY valid JSON."""


def extract_experience_years(text: str) -> tuple[int | None, int | None]:
    """Deterministically extract min/max years of experience from job text."""
    patterns_range = [
        r"years?\s+of\s+experience\s*[:\-]?\s*(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})",
        r"(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience",
        r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b",
    ]
    for pattern in patterns_range:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            lo, hi = int(match.group(1)), int(match.group(2))
            if lo <= 30 and hi <= 40:
                return (min(lo, hi), max(lo, hi))

    patterns_single = [
        r"years?\s+of\s+experience\s*[:\-]?\s*(\d{1,2})\s*\+?",
        r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?experience",
        r"\b(\d{1,2})\s*\+\s*(?:years?|yrs?)\b",
    ]
    for pattern in patterns_single:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            val = int(match.group(1))
            if val <= 30:
                return (val, None)

    return (None, None)


def refine_extracted_data(extracted: ExtractedJobData, raw: RawJobDetail) -> ExtractedJobData:
    """Validate and enforce consistency before upserting to the database."""
    # 1. Always preserve the full scraped description
    extracted.description = raw.raw_text

    # 2. Fill posted_at and location hints if LLM omitted them
    if not extracted.posted_at and raw.posted_at_hint:
        extracted.posted_at = raw.posted_at_hint

    if any([raw.city_hint, raw.state_hint, raw.country_hint]):
        if extracted.location is None:
            extracted.location = ExtractedLocation(
                country=raw.country_hint,
                state=raw.state_hint,
                city=raw.city_hint,
            )
        else:
            if not extracted.location.city and raw.city_hint:
                extracted.location.city = raw.city_hint
            if not extracted.location.state and raw.state_hint:
                extracted.location.state = raw.state_hint
            if not extracted.location.country and raw.country_hint:
                extracted.location.country = raw.country_hint

    # 3. Fallback to deterministic regex on full text if LLM missed experience years
    if extracted.experience_min is None and extracted.experience_max is None:
        exp_min, exp_max = extract_experience_years(raw.raw_text)
        extracted.experience_min = exp_min
        extracted.experience_max = exp_max

    # 3b. Fill employment_type from hint if LLM returned UNKNOWN
    if extracted.employment_type in {None, EmploymentType.UNKNOWN} and raw.employment_type_hint:
        try:
            extracted.employment_type = EmploymentType(raw.employment_type_hint)
        except ValueError:
            pass

    # 4. Ensure experience_min <= experience_max if both are present
    if (
        extracted.experience_min is not None
        and extracted.experience_max is not None
        and extracted.experience_min > extracted.experience_max
    ):
        extracted.experience_min, extracted.experience_max = extracted.experience_max, extracted.experience_min

    # 4. Enforce seniority consistency with experience & title
    title_lower = extracted.title.lower()
    exp = extracted.experience_min or extracted.experience_max
    if exp is not None:
        if exp >= 10 and extracted.seniority_level in {
            None,
            SeniorityLevel.UNKNOWN,
            SeniorityLevel.ENTRY_LEVEL,
            SeniorityLevel.JUNIOR,
            SeniorityLevel.MID_LEVEL,
        }:
            if any(k in title_lower for k in ("lead", "architect", "principal", "staff")):
                extracted.seniority_level = SeniorityLevel.LEAD
            else:
                extracted.seniority_level = SeniorityLevel.SENIOR
        elif 5 <= exp < 10 and extracted.seniority_level in {
            None,
            SeniorityLevel.UNKNOWN,
            SeniorityLevel.ENTRY_LEVEL,
            SeniorityLevel.JUNIOR,
        }:
            extracted.seniority_level = SeniorityLevel.SENIOR if exp >= 6 or "senior" in title_lower else SeniorityLevel.MID_LEVEL

    return extracted


class AIJobExtractor:
    """Transforms RawJobDetail into ExtractedJobData via an OpenAI-compatible LLM (with a deterministic fallback)."""

    def __init__(self, api_url: str, api_key: str, model: str) -> None:
        self.api_url = api_url
        self.api_key = api_key
        self.model = model

    async def extract(self, raw: RawJobDetail) -> ExtractedJobData:
        if not self.api_key:
            logger.debug("No LLM_API_KEY configured; using deterministic fallback extraction for %s.", raw.source_job_id)
            return refine_extracted_data(self._fallback_extract(raw), raw)

        user_prompt = (
            f"URL: {raw.url}\n"
            f"Title Hint: {raw.title_hint or ''}\n"
            f"Location Hint: city={raw.city_hint or ''}, state={raw.state_hint or ''}, country={raw.country_hint or ''}\n"
            f"Department Hint: {raw.department_hint or ''}\n"
            f"Work Mode Hint: {raw.work_mode_hint or ''}\n"
            f"Employment Type Hint: {raw.employment_type_hint or ''}\n"
            f"Seniority Hint: {raw.seniority_hint or ''}\n"
            f"Posted At Hint: {raw.posted_at_hint.isoformat() if raw.posted_at_hint else ''}\n\n"
            f"Raw Content:\n{raw.raw_text}"
        )

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(self.api_url, headers=headers, json=payload)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]

        data = json.loads(content)
        # Always use the real scraped description; don't rely on LLM echoing it
        data["description"] = raw.raw_text
        if not data.get("title"):
            data["title"] = raw.title_hint or "Untitled Role"
        result = ExtractedJobData.model_validate(data)
        return refine_extracted_data(result, raw)

    @staticmethod
    def _fallback_extract(raw: RawJobDetail) -> ExtractedJobData:
        """Deterministic mapping using structured hints + regex when no LLM API key is set."""
        work_hint = (raw.work_mode_hint or "").lower()
        text_lower = raw.raw_text.lower()
        work_mode = WorkMode.UNKNOWN
        if "remote" in work_hint or "remote" in text_lower:
            work_mode = WorkMode.REMOTE
        elif "hybrid" in work_hint or "hybrid" in text_lower:
            work_mode = WorkMode.HYBRID
        elif "onsite" in work_hint or "on-site" in work_hint or "onsite" in text_lower:
            work_mode = WorkMode.ONSITE

        emp_hint = (raw.employment_type_hint or "").lower()
        employment_type = EmploymentType.UNKNOWN
        if "regular" in emp_hint or "full" in emp_hint:
            employment_type = EmploymentType.FULL_TIME
        elif "part" in emp_hint:
            employment_type = EmploymentType.PART_TIME
        elif "intern" in emp_hint or "intern" in (raw.title_hint or "").lower():
            employment_type = EmploymentType.INTERNSHIP
        elif "contract" in emp_hint:
            employment_type = EmploymentType.CONTRACT

        sen_hint = f"{raw.seniority_hint or ''} {raw.title_hint or ''}".lower()
        seniority = SeniorityLevel.UNKNOWN
        if "intern" in sen_hint:
            seniority = SeniorityLevel.INTERN
        elif "entry" in sen_hint:
            seniority = SeniorityLevel.ENTRY_LEVEL
        elif "junior" in sen_hint:
            seniority = SeniorityLevel.JUNIOR
        elif "senior" in sen_hint or "sr." in sen_hint:
            seniority = SeniorityLevel.SENIOR
        elif "lead" in sen_hint or "principal" in sen_hint:
            seniority = SeniorityLevel.LEAD
        elif "manager" in sen_hint:
            seniority = SeniorityLevel.MANAGER
        elif "director" in sen_hint:
            seniority = SeniorityLevel.DIRECTOR

        exp_min, exp_max = extract_experience_years(raw.raw_text)

        location = None
        if any([raw.city_hint, raw.state_hint, raw.country_hint]):
            location = ExtractedLocation(
                city=raw.city_hint,
                state=raw.state_hint,
                country=raw.country_hint,
            )
        elif raw.location_hint:
            parts = [p.strip() for p in raw.location_hint.split(",") if p.strip()]
            if len(parts) >= 3:
                location = ExtractedLocation(city=parts[0], state=parts[1], country=parts[-1])
            elif len(parts) == 2:
                location = ExtractedLocation(city=parts[0], country=parts[1])
            elif len(parts) == 1:
                location = ExtractedLocation(country=parts[0])

        return ExtractedJobData(
            title=raw.title_hint or "Untitled Role",
            description=raw.raw_text,
            employment_type=employment_type,
            experience_min=exp_min,
            experience_max=exp_max,
            seniority_level=seniority,
            department=raw.department_hint,
            work_mode=work_mode,
            posted_at=raw.posted_at_hint,
            location=location,
        )
