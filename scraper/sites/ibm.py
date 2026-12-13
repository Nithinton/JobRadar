import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import Browser, BrowserContext, Playwright, Route, async_playwright

from core.http import JobClosedError, PauseAction, RateLimitSafeClient, ScraperStoppedByUser, JobSkippedByUser
from core.models import CompanySeed, CompanySize, JobStub, RawJobDetail
from core.runner import BaseSiteScraper

logger = logging.getLogger(__name__)

IBM_SEARCH_URL = "https://www-api.ibm.com/search/api/v2"
IBM_PAGE_SIZE = 100


class IBMCareersScraper(BaseSiteScraper):
    """IBM Careers adapter: Search API v2 for listings + Playwright for JS-rendered job details."""

    source_name = "careers.ibm.com"
    company = CompanySeed(
        name="IBM",
        website="https://www.ibm.com/in-en/careers/search",
        logo_url="https://assets.ibm.com/is/image/ibm/Logo_13-striped_logo",
        industry="Information Technology",
        company_size=CompanySize.SIZE_10000_PLUS,
    )

    def __init__(self, query: str = "", max_pages: int | None = None, country: str = "India") -> None:
        self.query = query
        self.max_pages = max_pages
        self.country = country
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._context_uses = 0

    async def _get_browser(self) -> Browser:
        if self._browser is None:
            self._playwright = await async_playwright().start()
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
            self._browser = await self._playwright.chromium.launch(**launch_kwargs)
        return self._browser

    @staticmethod
    async def _block_heavy_assets(route: Route) -> None:
        if route.request.resource_type in {"image", "font", "media", "stylesheet"}:
            await route.abort()
        else:
            await route.continue_()

    async def _get_context(self, force_rotate: bool = False) -> BrowserContext:
        if force_rotate or self._context_uses >= 50:
            if self._context is not None:
                await self._context.close()
                self._context = None
                self._context_uses = 0

        if self._context is None:
            browser = await self._get_browser()
            self._context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                )
            )
            await self._context.route("**/*", self._block_heavy_assets)
        self._context_uses += 1
        return self._context

    async def close(self) -> None:
        if self._context is not None:
            await self._context.close()
            self._context = None
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    @staticmethod
    def extract_job_id(url: str, fallback_id: str) -> str:
        parsed = urlparse(url)
        job_ids = parse_qs(parsed.query).get("jobId")
        if job_ids and job_ids[0].strip():
            return job_ids[0].strip()
        return fallback_id

    @staticmethod
    def extract_city(field_keyword_19: str | None) -> str | None:
        if not field_keyword_19:
            return None
        city = field_keyword_19.split(",")[0].strip()
        return city.title() if city.isupper() else city

    @staticmethod
    def build_search_payload(query: str, size: int, offset: int, country: str = "India") -> dict:
        must = [{"query_string": {"query": query}}] if query else []
        country_filter = {"term": {"field_keyword_05": country}} if country else {"match_all": {}}
        payload = {
            "appId": "careers",
            "scopes": ["careers2"],
            "query": {"bool": {"must": must}},
            "aggs": {
                "field_keyword_172": {
                    "filter": country_filter,
                    "aggs": {
                        "field_keyword_17": {"terms": {"field": "field_keyword_17", "size": 6}},
                        "field_keyword_17_count": {"cardinality": {"field": "field_keyword_17"}},
                    },
                },
                "field_keyword_083": {
                    "filter": country_filter,
                    "aggs": {
                        "field_keyword_08": {"terms": {"field": "field_keyword_08", "size": 6}},
                        "field_keyword_08_count": {"cardinality": {"field": "field_keyword_08"}},
                    },
                },
                "field_keyword_184": {
                    "filter": country_filter,
                    "aggs": {
                        "field_keyword_18": {"terms": {"field": "field_keyword_18", "size": 6}},
                        "field_keyword_18_count": {"cardinality": {"field": "field_keyword_18"}},
                    },
                },
                "field_keyword_055": {
                    "filter": {"match_all": {}},
                    "aggs": {
                        "field_keyword_05": {"terms": {"field": "field_keyword_05", "size": 1000}},
                        "field_keyword_05_count": {"cardinality": {"field": "field_keyword_05"}},
                    },
                },
            },
            "size": size,
            "from": offset,
            "sort": [{"dcdate": "desc"}, {"_score": "desc"}],
            "lang": "zz",
            "localeSelector": {},
            "sm": {"query": query, "lang": "zz"},
            "_source": [
                "_id",
                "title",
                "url",
                "dcdate",
                "description",
                "language",
                "entitled",
                "field_keyword_05",
                "field_keyword_08",
                "field_keyword_17",
                "field_keyword_18",
                "field_keyword_19",
            ],
        }
        if country:
            payload["post_filter"] = {"term": {"field_keyword_05": country}}
        return payload

    async def fetch_listings(self, http: RateLimitSafeClient) -> list[JobStub]:
        stubs: list[JobStub] = []
        seen_ids: set[str] = set()
        offset = 0
        page = 0

        while True:
            if self.max_pages is not None and page >= self.max_pages:
                break

            payload = self.build_search_payload(self.query, IBM_PAGE_SIZE, offset, country=self.country)
            resp = await http.request("POST", IBM_SEARCH_URL, json=payload)
            data = resp.json()

            hits = data.get("hits", {}).get("hits", [])
            if not hits:
                break

            for hit in hits:
                src = hit.get("_source", {})
                url = (src.get("url") or "").strip()
                if not url:
                    continue
                job_id = self.extract_job_id(url, str(hit.get("_id") or "").strip())
                if not job_id or job_id in seen_ids:
                    continue

                seen_ids.add(job_id)
                country = src.get("field_keyword_05")
                city = self.extract_city(src.get("field_keyword_19"))
                loc_parts = [p for p in [city, country] if p]

                stubs.append(
                    JobStub(
                        source_job_id=job_id,
                        url=url,
                        title_hint=src.get("title"),
                        location_hint=", ".join(loc_parts) if loc_parts else None,
                        metadata={
                            "dcdate": src.get("dcdate"),
                            "country": country,
                            "city": city,
                            "department": src.get("field_keyword_08"),
                            "work_mode": src.get("field_keyword_17"),
                            "seniority": src.get("field_keyword_18"),
                        },
                    )
                )

            total = data.get("hits", {}).get("total", {})
            total_count = total.get("value", 0) if isinstance(total, dict) else int(total or 0)
            offset += len(hits)
            page += 1
            if offset >= total_count:
                break

            await http.polite_sleep()

        return stubs

    async def fetch_job_detail(self, http: RateLimitSafeClient, stub: JobStub) -> RawJobDetail:
        force_rotate = False
        while True:
            context = await self._get_context(force_rotate=force_rotate)
            force_rotate = False
            page = await context.new_page()
            try:
                response = await page.goto(stub.url, wait_until="domcontentloaded", timeout=30000)
                status = response.status if response else 0
                if status in (403, 429):
                    raise RuntimeError(f"HTTP {status} from IBM detail page")

                if "closedjob" in page.url.lower():
                    raise JobClosedError(f"IBM job {stub.source_job_id} redirected to closedjob ({page.url})")

                await page.wait_for_function(
                    "() => window.location.href.toLowerCase().includes('closedjob') || "
                    "((document.querySelector('#jobDetailWidget')?.innerText || '').trim().length > 50)",
                    timeout=20000,
                )
                if "closedjob" in page.url.lower():
                    raise JobClosedError(f"IBM job {stub.source_job_id} redirected to closedjob ({page.url})")

                html = await page.content()
                detail = self.parse_detail_html(stub, html)
                if not detail.raw_text or len(detail.raw_text.strip()) < 50:
                    raise RuntimeError(f"Empty job description extracted from {stub.url}")
                logger.info("[%s] Extracted %d chars from %s", self.source_name, len(detail.raw_text), stub.url)
                return detail
            except JobClosedError:
                raise
            except Exception as exc:
                if "closedjob" in page.url.lower():
                    raise JobClosedError(f"IBM job {stub.source_job_id} redirected to closedjob ({page.url})") from exc
                force_rotate = True
                action = http.on_pause(f"Failed/Blocked loading {stub.url}: {exc}")
                if action == PauseAction.STOP:
                    raise ScraperStoppedByUser("Stopped by user during IBM detail page fetch.") from exc
                if action == PauseAction.SKIP:
                    raise JobSkippedByUser(f"Skipped job {stub.source_job_id} by user.") from exc
            finally:
                await page.close()

    @staticmethod
    def _parse_dcdate(dcdate: str | None) -> datetime | None:
        if not dcdate:
            return None
        try:
            dt = datetime.fromisoformat(dcdate.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    @classmethod
    def parse_detail_html(cls, stub: JobStub, html: str) -> RawJobDetail:
        soup = BeautifulSoup(html, "html.parser")
        meta = stub.metadata or {}

        # Extract sidebar key-value fields
        sidebar_data: dict[str, str] = {}
        for field_div in soup.select("aside.aside .article__content__view__field"):
            label_el = field_div.select_one(".article__content__view__field__label")
            value_el = field_div.select_one(".article__content__view__field__value")
            if not value_el:
                continue
            val = value_el.get_text(" ", strip=True)
            lbl = label_el.get_text(" ", strip=True).lower() if label_el else ""
            if lbl and val:
                sidebar_data[lbl] = val

        city = (
            sidebar_data.get("city / township / village")
            or sidebar_data.get("city/township/village")
            or sidebar_data.get("city")
            or meta.get("city")
        )
        state = (
            sidebar_data.get("state / province")
            or sidebar_data.get("state/province")
            or sidebar_data.get("state")
        )
        country = sidebar_data.get("country") or meta.get("country")
        department = (
            sidebar_data.get("area of work")
            or sidebar_data.get("department")
            or meta.get("department")
        )
        work_mode = (
            sidebar_data.get("work arrangement")
            or sidebar_data.get("work mode")
            or meta.get("work_mode")
        )
        employment_type = sidebar_data.get("employment type")

        # Extract description from #jobDetailWidget, excluding collapsible boilerplate <details>
        widget = soup.select_one("#jobDetailWidget")
        if widget:
            for collapsible in widget.select("details.article.article--details"):
                collapsible.decompose()
            for tag in widget(["script", "style"]):
                tag.decompose()
            raw_text = widget.get_text("\n", strip=True)
        else:
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()
            raw_text = (soup.find("main") or soup.body or soup).get_text("\n", strip=True)

        return RawJobDetail(
            source_job_id=stub.source_job_id,
            url=stub.url,
            raw_text=raw_text,
            title_hint=stub.title_hint,
            location_hint=stub.location_hint,
            country_hint=country,
            state_hint=state,
            city_hint=city,
            department_hint=department,
            work_mode_hint=work_mode,
            employment_type_hint=employment_type,
            seniority_hint=meta.get("seniority"),
            posted_at_hint=cls._parse_dcdate(meta.get("dcdate")),
            metadata=meta,
        )
