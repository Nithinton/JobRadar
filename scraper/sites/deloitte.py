import logging
import math
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

from core.http import JobClosedError, RateLimitSafeClient
from core.models import CompanySeed, CompanySize, JobStub, RawJobDetail
from core.runner import BaseSiteScraper

logger = logging.getLogger(__name__)

DELOITTE_BASE_URL = "https://southasiacareers.deloitte.com"
DELOITTE_LISTING_PATH = "/go/Deloitte-India/718244/"
DELOITTE_PAGE_SIZE = 25


class DeloitteCareersScraper(BaseSiteScraper):
    """Deloitte India (SuccessFactors) scraper using polite HTML pagination + AI detail extraction."""

    source_name = "southasiacareers.deloitte.com"
    company = CompanySeed(
        name="Deloitte",
        website="https://southasiacareers.deloitte.com/go/Deloitte-India/718244/",
        logo_url="https://www.deloitte.com/content/dam/assets-shared/logos/svg/a-d/deloitte.svg",
        industry="Professional Services",
        company_size=CompanySize.SIZE_10000_PLUS,
    )

    def __init__(self, query: str = "", max_pages: int | None = None) -> None:
        self.query = query.strip()
        self.max_pages = max_pages

    @staticmethod
    def _build_listing_url(offset: int, query: str) -> str:
        path = DELOITTE_LISTING_PATH if offset == 0 else f"{DELOITTE_LISTING_PATH}{offset}/"
        q_param = quote_plus(query)
        return f"{DELOITTE_BASE_URL}{path}?q={q_param}&sortColumn=referencedate&sortDirection=desc"

    @staticmethod
    def _extract_job_id(href: str) -> str | None:
        match = re.search(r"/(\d+)/?(?:\?.*)?$", href.strip())
        return match.group(1) if match else None

    @staticmethod
    def _parse_location(raw_loc: str | None) -> tuple[str | None, str | None]:
        """Parse 'Bengaluru, IN' -> ('Bengaluru', 'India') for Deloitte India."""
        if not raw_loc:
            return (None, None)
        parts = [p.strip() for p in raw_loc.split(",") if p.strip()]
        if not parts:
            return (None, None)
        city = parts[0]
        return (city, "India")

    @staticmethod
    def _parse_date(raw_date: str | None) -> datetime | None:
        if not raw_date:
            return None
        cleaned = " ".join(raw_date.split())
        for fmt in ("%b %d, %Y", "%B %d, %Y", "%a %b %d %H:%M:%S %Z %Y"):
            try:
                return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        return None

    @classmethod
    def parse_total_jobs(cls, soup: BeautifulSoup) -> int | None:
        label = soup.select_one("span.paginationLabel")
        if not label:
            return None
        bolds = label.find_all("b")
        if len(bolds) >= 2:
            digits = re.sub(r"\D", "", bolds[1].get_text(strip=True))
            if digits:
                return int(digits)
        match = re.search(r"of\s+([\d,]+)", label.get_text(" ", strip=True))
        if match:
            return int(match.group(1).replace(",", ""))
        return None

    @classmethod
    def parse_listing_rows(cls, soup: BeautifulSoup) -> list[JobStub]:
        stubs: list[JobStub] = []
        for row in soup.select("table.searchResults tbody tr.data-row"):
            link = row.select_one("td.colTitle a.jobTitle-link")
            if not link:
                continue
            href = (link.get("href") or "").strip()
            job_id = cls._extract_job_id(href)
            if not job_id:
                continue

            title_text = " ".join(link.get_text(" ", strip=True).split())
            loc_el = row.select_one("td.colLocation span.jobLocation") or row.select_one("span.jobLocation")
            loc_text = " ".join(loc_el.get_text(" ", strip=True).split()) if loc_el else None
            city_hint, country_hint = cls._parse_location(loc_text)

            date_el = row.select_one("td.colDate span.jobDate") or row.select_one("span.jobDate")
            date_text = " ".join(date_el.get_text(" ", strip=True).split()) if date_el else None

            stubs.append(
                JobStub(
                    source_job_id=job_id,
                    url=urljoin(DELOITTE_BASE_URL, href),
                    title_hint=title_text or None,
                    location_hint=loc_text,
                    metadata={
                        "city_hint": city_hint,
                        "country_hint": country_hint,
                        "posted_date_text": date_text,
                    },
                )
            )
        return stubs

    async def fetch_listings(self, http: RateLimitSafeClient) -> list[JobStub]:
        first_url = self._build_listing_url(0, self.query)
        resp = await http.request("GET", first_url)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        total_jobs = self.parse_total_jobs(soup) or 0
        total_pages = max(1, math.ceil(total_jobs / DELOITTE_PAGE_SIZE)) if total_jobs else 1
        if self.max_pages is not None:
            total_pages = min(total_pages, self.max_pages)

        logger.info("[%s] Total reported jobs=%d (~%d pages)", self.source_name, total_jobs, total_pages)

        seen_ids: set[str] = set()
        all_stubs: list[JobStub] = []

        def _collect(page_stubs: list[JobStub]) -> int:
            added = 0
            for stub in page_stubs:
                if stub.source_job_id not in seen_ids:
                    seen_ids.add(stub.source_job_id)
                    all_stubs.append(stub)
                    added += 1
            return added

        _collect(self.parse_listing_rows(soup))

        for page_idx in range(1, total_pages):
            await http.polite_sleep()
            offset = page_idx * DELOITTE_PAGE_SIZE
            page_url = self._build_listing_url(offset, self.query)
            page_resp = await http.request("GET", page_url)
            page_resp.raise_for_status()

            page_soup = BeautifulSoup(page_resp.text, "html.parser")
            page_stubs = self.parse_listing_rows(page_soup)
            if not page_stubs:
                logger.info("[%s] No rows at offset=%d; stopping pagination.", self.source_name, offset)
                break
            _collect(page_stubs)
            if page_idx % 10 == 0 or page_idx == total_pages - 1:
                logger.info("[%s] Paginated %d/%d pages (%d stubs)", self.source_name, page_idx + 1, total_pages, len(all_stubs))

        return all_stubs

    async def fetch_job_detail(self, http: RateLimitSafeClient, stub: JobStub) -> RawJobDetail:
        await http.polite_sleep()
        resp = await http.request("GET", stub.url)
        if resp.status_code in {404, 410}:
            raise JobClosedError(f"Deloitte job {stub.source_job_id} returned HTTP {resp.status_code}")
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        desc_el = soup.select_one("span.jobdescription")
        if not desc_el:
            raise JobClosedError(f"Deloitte job {stub.source_job_id} has no jobdescription (likely closed)")

        # Strip images, SVGs, scripts, and styles so only clean text goes to AI extraction
        for tag in desc_el.select("img, svg, script, style, noscript, picture"):
            tag.decompose()

        raw_text = desc_el.get_text("\n", strip=True)
        if not raw_text or "no longer available" in raw_text.lower():
            raise JobClosedError(f"Deloitte job {stub.source_job_id} is no longer available")

        meta_addr = soup.select_one('meta[itemprop="streetAddress"]')
        loc_hint = stub.location_hint or (meta_addr.get("content") if meta_addr else None)
        city_hint = stub.metadata.get("city_hint")
        country_hint = stub.metadata.get("country_hint")
        if not city_hint and loc_hint:
            city_hint, country_hint = self._parse_location(loc_hint)

        meta_date = soup.select_one('meta[itemprop="datePosted"]')
        posted_at = self._parse_date(stub.metadata.get("posted_date_text")) or (
            self._parse_date(meta_date.get("content")) if meta_date else None
        )

        return RawJobDetail(
            source_job_id=stub.source_job_id,
            url=stub.url,
            raw_text=raw_text,
            title_hint=stub.title_hint,
            location_hint=loc_hint,
            city_hint=city_hint,
            country_hint=country_hint,
            employment_type_hint="FULL_TIME",
            posted_at_hint=posted_at,
            metadata=stub.metadata,
        )
