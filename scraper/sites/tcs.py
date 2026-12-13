import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from core.http import JobClosedError, RateLimitSafeClient
from core.models import CompanySeed, CompanySize, JobStub, RawJobDetail
from core.runner import BaseSiteScraper

logger = logging.getLogger(__name__)

TCS_BASE_URL = "https://ibegin.tcsapps.com"
TCS_SEARCH_PAGE_URL = f"{TCS_BASE_URL}/candidate/next/en-IN/jobs/search?page=1&size=50&regular=true&walkin=true"
TCS_SEARCH_API_PATH = "/candidate/next/api/en-IN/search/jobs"
TCS_DETAIL_API_URL = f"{TCS_BASE_URL}/candidate/next/api/en-IN/job/desc"
TCS_PAGE_SIZE = 50


class TCSCareersScraper(BaseSiteScraper):
    """TCS iBegin (India) scraper: Playwright session for search API pagination + httpx for job details."""

    source_name = "ibegin.tcsapps.com"
    company = CompanySeed(
        name="TCS",
        website=f"{TCS_BASE_URL}/candidate/next/en-IN/jobs/search",
        logo_url="https://www.tcs.com/content/dam/global-tcs/en/images/home/dark-theme.svg",
        industry="Information Technology",
        company_size=CompanySize.SIZE_10000_PLUS,
    )

    def __init__(self, query: str = "", max_pages: int | None = None) -> None:
        self.query = query.strip()
        self.max_pages = max_pages

    @staticmethod
    def _extract_numeric_id(source_job_id: str) -> str:
        digits = re.sub(r"\D", "", source_job_id)
        return digits or source_job_id

    @staticmethod
    def _parse_date(raw_date: str | None) -> datetime | None:
        if not raw_date:
            return None
        cleaned = raw_date.strip()
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%b %d, %Y", "%d %B %Y"):
            try:
                return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        return None

    @classmethod
    def parse_search_items(cls, items: list[dict]) -> list[JobStub]:
        stubs: list[JobStub] = []
        for item in items:
            jid = str(item.get("id") or "").strip()
            if not jid:
                continue
            loc = (item.get("location") or "").strip() or None
            stubs.append(
                JobStub(
                    source_job_id=jid,
                    url=f"{TCS_BASE_URL}/candidate/next/en-IN/jobs/{jid}",
                    title_hint=(item.get("title") or "").strip() or None,
                    location_hint=loc,
                    metadata={
                        "domain": item.get("domain"),
                        "min_exp": item.get("minimumExperienceInYears"),
                        "max_exp": item.get("maximumExperienceInYears"),
                        "apply_by": item.get("applyBy"),
                        "skills": item.get("skills") or [],
                        "walk_in": bool(item.get("walkIn")),
                    },
                )
            )
        return stubs

    async def fetch_listings(self, http: RateLimitSafeClient) -> list[JobStub]:
        all_items: list[dict] = []
        seen_ids: set[str] = set()

        async with async_playwright() as p:
            exe_path = os.environ.get("PLAYWRIGHT_EXECUTABLE_PATH")
            if not exe_path:
                for cand in ("/usr/bin/google-chrome", "/usr/bin/chromium-browser", "/usr/bin/chromium"):
                    if Path(cand).exists():
                        exe_path = cand
                        break
            launch_kwargs: dict = {
                "headless": True,
                "args": ["--no-sandbox", "--disable-dev-shm-usage"],
            }
            if exe_path:
                launch_kwargs["executable_path"] = exe_path
            browser = await p.chromium.launch(**launch_kwargs)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                )
            )
            page = await context.new_page()
            try:
                async def _goto_and_capture(page_num: int) -> dict:
                    url = (
                        f"{TCS_BASE_URL}/candidate/next/en-IN/jobs/search"
                        f"?page={page_num}&size={TCS_PAGE_SIZE}&regular=true&walkin=true"
                    )
                    if self.query:
                        from urllib.parse import quote_plus
                        url += f"&search={quote_plus(self.query)}"
                    async with page.expect_response(
                        lambda r: TCS_SEARCH_API_PATH in r.url and r.status == 200,
                        timeout=35000,
                    ) as resp_info:
                        await page.goto(url, wait_until="domcontentloaded", timeout=35000)
                    resp = await resp_info.value
                    return await resp.json()

                first_resp = await _goto_and_capture(1)
                first_payload = first_resp.get("payload") or {}
                total_pages = int(first_payload.get("totalPages") or 1)
                total_elements = int(first_payload.get("totalElements") or 0)
                if self.max_pages is not None:
                    total_pages = min(total_pages, self.max_pages)

                logger.info("[%s] Total reported jobs=%d (~%d pages)", self.source_name, total_elements, total_pages)

                for item in first_payload.get("content") or []:
                    jid = str(item.get("id") or "").strip()
                    if jid and jid not in seen_ids:
                        seen_ids.add(jid)
                        all_items.append(item)

                for page_num in range(2, total_pages + 1):
                    await http.polite_sleep()
                    resp_json = await _goto_and_capture(page_num)
                    content = (resp_json.get("payload") or {}).get("content") or []
                    if not content:
                        break
                    for item in content:
                        jid = str(item.get("id") or "").strip()
                        if jid and jid not in seen_ids:
                            seen_ids.add(jid)
                            all_items.append(item)
                    if page_num % 5 == 0 or page_num == total_pages:
                        logger.info("[%s] Paginated %d/%d pages (%d stubs)", self.source_name, page_num, total_pages, len(all_items))
            finally:
                await context.close()
                await browser.close()

        return self.parse_search_items(all_items)

    @classmethod
    def parse_detail_payload(cls, stub: JobStub, payload: dict) -> RawJobDetail:
        meta = stub.metadata or {}
        title = (payload.get("title") or stub.title_hint or "").strip() or None
        city = (payload.get("location") or stub.location_hint or "").strip() or None
        country = (payload.get("country") or "India").strip() or "India"
        department = (payload.get("functionName") or meta.get("domain") or "").strip() or None
        experience = (payload.get("experience") or "").strip()
        if not experience and meta.get("min_exp") is not None:
            lo, hi = meta.get("min_exp"), meta.get("max_exp")
            experience = f"{lo} - {hi} Years" if hi is not None else f"{lo}+ Years"

        skills = (payload.get("skilldetail") or ", ".join(meta.get("skills") or [])).strip()
        qualifications = (payload.get("qualifications") or "").strip()
        role = (payload.get("role") or "").strip()
        raw_desc_html = (payload.get("description") or "").strip()
        desc_text = ""
        if raw_desc_html:
            soup = BeautifulSoup(raw_desc_html, "html.parser")
            for tag in soup(["script", "style", "img", "svg"]):
                tag.decompose()
            desc_text = soup.get_text("\n", strip=True)

        sections = [
            f"Title: {title}" if title else "",
            f"Function / Department: {department}" if department else "",
            f"Role: {role}" if role else "",
            f"Experience: {experience}" if experience else "",
            f"Location: {city}, {country}" if city else f"Country: {country}",
            f"Skills: {skills}" if skills else "",
            f"Qualifications: {qualifications}" if qualifications else "",
            desc_text,
        ]
        raw_text = "\n".join(s for s in sections if s)

        posted_at = cls._parse_date(payload.get("applyby") or meta.get("apply_by"))

        return RawJobDetail(
            source_job_id=stub.source_job_id,
            url=stub.url,
            raw_text=raw_text,
            title_hint=title,
            location_hint=f"{city}, {country}" if city else country,
            country_hint=country,
            city_hint=city,
            department_hint=department,
            employment_type_hint="FULL_TIME",
            posted_at_hint=posted_at,
            metadata=meta,
        )

    async def fetch_job_detail(self, http: RateLimitSafeClient, stub: JobStub) -> RawJobDetail:
        await http.polite_sleep()
        numeric_id = self._extract_numeric_id(stub.source_job_id)
        resp = await http.request(
            "GET",
            f"{TCS_DETAIL_API_URL}/{numeric_id}",
            headers={
                "Origin": TCS_BASE_URL,
                "Referer": stub.url,
                "Accept": "application/json, text/plain, */*",
            },
        )
        if resp.status_code in {404, 410}:
            raise JobClosedError(f"TCS job {stub.source_job_id} returned HTTP {resp.status_code}")
        resp.raise_for_status()

        data = resp.json()
        payload = data.get("payload")
        if not data.get("result") or not isinstance(payload, dict) or not payload.get("jobId"):
            raise JobClosedError(f"TCS job {stub.source_job_id} has no active detail payload")

        return self.parse_detail_payload(stub, payload)
