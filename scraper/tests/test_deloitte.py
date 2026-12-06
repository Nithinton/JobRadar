from datetime import datetime, timezone
import uuid
from unittest.mock import AsyncMock, MagicMock

from bs4 import BeautifulSoup

from core.api_client import JobRadarAPIClient, normalize_location
from core.models import ExtractedLocation
from sites.deloitte import DeloitteCareersScraper


SAMPLE_LISTING_HTML = """
<div class="pagination-label-row">
  <span class="paginationLabel">Results <b>1 – 25</b> of <b>2209</b></span>
</div>
<table class="searchResults full table table-striped table-hover">
  <tbody>
    <tr class="data-row">
      <td class="colTitle">
        <a href="/job/Bengaluru-T&amp;T-HC-WT-Instructional-Design-Consultant/61361844/" class="jobTitle-link">
          T&amp;T- HC- WT- Instructional Design- Consultant- Mumbai, Delhi, Bangalore
        </a>
      </td>
      <td class="colLocation hidden-phone">
        <span class="jobLocation">Bengaluru, IN</span>
      </td>
      <td class="colDate hidden-phone">
        <span class="jobDate">Dec 5, 2026</span>
      </td>
    </tr>
  </tbody>
</table>
"""


def test_deloitte_parse_total_and_rows() -> None:
    soup = BeautifulSoup(SAMPLE_LISTING_HTML, "html.parser")
    assert DeloitteCareersScraper.parse_total_jobs(soup) == 2209

    stubs = DeloitteCareersScraper.parse_listing_rows(soup)
    assert len(stubs) == 1
    stub = stubs[0]
    assert stub.source_job_id == "61361844"
    assert stub.url == "https://southasiacareers.deloitte.com/job/Bengaluru-T&T-HC-WT-Instructional-Design-Consultant/61361844/"
    assert stub.title_hint == "T&T- HC- WT- Instructional Design- Consultant- Mumbai, Delhi, Bangalore"
    assert stub.metadata["city_hint"] == "Bengaluru"
    assert stub.metadata["country_hint"] == "India"
    assert DeloitteCareersScraper._parse_date(stub.metadata["posted_date_text"]) == datetime(
        2026, 12, 5, tzinfo=timezone.utc
    )


async def test_location_lookup_reuses_existing_seeded_rows() -> None:
    norm = normalize_location(ExtractedLocation(country="IN", state=None, city="Bangalore"))
    assert norm.country == "India"
    assert norm.city == "Bengaluru"

    multi_norm = normalize_location(
        ExtractedLocation(
            country="India",
            state="Haryana, Uttar Pradesh, Delhi",
            city="GURGAON, NOIDA, New Delhi",
        )
    )
    assert multi_norm.city == "Gurugram"
    assert multi_norm.state == "Haryana"

    existing_id = uuid.uuid4()
    client = JobRadarAPIClient("http://localhost:8000/api/v1")
    fake_get_resp = MagicMock(status_code=200)
    fake_get_resp.json.return_value = [
        {"id": str(existing_id), "country": "India", "state": "Delhi", "city": "Delhi"}
    ]
    fake_post = AsyncMock()
    client._client.get = AsyncMock(return_value=fake_get_resp)
    client._client.post = fake_post

    resolved = await client.get_or_create_location(
        ExtractedLocation(country="India", state="NCT", city="Delhi")
    )
    assert resolved == existing_id
    fake_post.assert_not_called()
    await client._client.aclose()


def test_ibm_payload_filters_by_india() -> None:
    from sites.ibm import IBMCareersScraper

    payload = IBMCareersScraper.build_search_payload(query="", size=30, offset=0)
    assert payload["post_filter"] == {"term": {"field_keyword_05": "India"}}
    assert payload["aggs"]["field_keyword_172"]["filter"] == {"term": {"field_keyword_05": "India"}}


def test_experience_extraction_handles_years_without_experience_word() -> None:
    from core.extractor import extract_experience_years

    assert extract_experience_years("Preferred Candidate Profile: 5-8 Years of Hands-on PySpark developer") == (5, 8)
    assert extract_experience_years("3+ yrs in distributed systems") == (3, None)
