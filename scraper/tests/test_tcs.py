from datetime import datetime, timezone

from sites.tcs import TCSCareersScraper


def test_tcs_parse_search_items_and_detail() -> None:
    items = [
        {
            "id": "436499J",
            "title": "Helpdesk Team Lead",
            "location": "Bengaluru",
            "domain": "BUSINESS PROCESS SERVICES",
            "minimumExperienceInYears": 12,
            "maximumExperienceInYears": 15,
            "applyBy": "2026-12-06T23:59:59+05:30",
            "skills": ["Human Resource"],
            "walkIn": False,
        }
    ]
    stubs = TCSCareersScraper.parse_search_items(items)
    assert len(stubs) == 1
    stub = stubs[0]
    assert stub.source_job_id == "436499J"
    assert stub.url == "https://ibegin.tcsapps.com/candidate/next/en-IN/jobs/436499J"
    assert stub.location_hint == "Bengaluru"
    assert TCSCareersScraper._extract_numeric_id(stub.source_job_id) == "436499"

    detail_payload = {
        "jobId": 436499,
        "title": "Helpdesk Team lead",
        "location": "Bengaluru",
        "qualifications": "BACHELOR OF COMMERCE",
        "skilldetail": "Human Resource",
        "experience": "12 - 15 Years",
        "role": "Executive",
        "description": "<p>Manage helpdesk operations.</p>",
        "country": "India",
        "functionName": "BUSINESS PROCESS SERVICES",
        "applyby": "2026-12-06 00:00:00",
    }
    raw = TCSCareersScraper.parse_detail_payload(stub, detail_payload)
    assert raw.city_hint == "Bengaluru"
    assert raw.country_hint == "India"
    assert raw.department_hint == "BUSINESS PROCESS SERVICES"
    assert raw.employment_type_hint == "FULL_TIME"
    assert raw.posted_at_hint == datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
    assert "Experience: 12 - 15 Years" in raw.raw_text
    assert "Manage helpdesk operations." in raw.raw_text
