from __future__ import annotations

import json
from collections.abc import Mapping

from job_intelligence.collectors.ashby import collect_ashby
from job_intelligence.collectors.eightfold import collect_eightfold
from job_intelligence.collectors.http_client import FetchedResponse
from job_intelligence.collectors.workable import collect_workable
from job_intelligence.source_config import SourceSpec
from job_intelligence.source_discovery import detect_source


class FakeClient:
    def __init__(self, routes: dict[str, list[FetchedResponse]]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, Mapping[str, object] | None]] = []

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, object] | None = None,
        allowed_statuses: set[int] | None = None,
    ) -> FetchedResponse:
        self.calls.append((url, params))
        return self.routes[url].pop(0)


def json_response(url: str, payload: object) -> FetchedResponse:
    return FetchedResponse(
        url=url,
        status_code=200,
        headers={"content-type": "application/json"},
        content=json.dumps(payload).encode("utf-8"),
    )


def spec_for(source_type: str, **options: object) -> SourceSpec:
    return SourceSpec(
        source_id=f"test_{source_type}",
        name=f"Test {source_type}",
        source_type=source_type,
        enabled=True,
        company="Example EPC",
        options=options,
    )


def test_collect_ashby_extracts_jobs_and_compensation() -> None:
    url = "https://api.ashbyhq.com/posting-api/job-board/example-epc"
    payload = {
        "jobs": [
            {
                "title": "Lead Piping Engineer",
                "location": "Mumbai, India",
                "secondaryLocations": [{"location": "Pune, India"}],
                "descriptionPlain": "AVEVA E3D piping layout lead.",
                "applyUrl": "https://jobs.ashbyhq.com/example-epc/1/application",
                "jobUrl": "https://jobs.ashbyhq.com/example-epc/1",
                "publishedAt": "2026-12-01T10:00:00Z",
                "employmentType": "FullTime",
                "department": "Piping",
                "team": "Plant Design",
                "compensation": {"compensationTierSummary": "INR 30L - 40L"},
            }
        ]
    }
    client = FakeClient({url: [json_response(url, payload)]})
    result = collect_ashby(spec_for("ashby", board_name="example-epc"), client)

    assert len(result.jobs) == 1
    job = result.jobs[0]
    assert job.title == "Lead Piping Engineer"
    assert job.location == "Mumbai, India, Pune, India"
    assert job.salary_text == "INR 30L - 40L"
    assert job.skills_text == "Piping; Plant Design"


def test_collect_workable_extracts_jobs_and_location() -> None:
    url = "https://apply.workable.com/api/v1/widget/accounts/example-epc"
    payload = {
        "jobs": [
            {
                "title": "Senior E3D Piping Designer",
                "city": "Abu Dhabi",
                "state": "Abu Dhabi",
                "country": "United Arab Emirates",
                "description": "<p>SP3D and E3D modeling.</p>",
                "url": "https://apply.workable.com/example-epc/j/ABC123/",
                "published_on": "2026-11-30",
                "employment_type": "Contract",
                "department": "Engineering",
            }
        ]
    }
    client = FakeClient({url: [json_response(url, payload)]})
    result = collect_workable(spec_for("workable", account="example-epc"), client)

    assert len(result.jobs) == 1
    job = result.jobs[0]
    assert job.title == "Senior E3D Piping Designer"
    assert job.location == "Abu Dhabi, Abu Dhabi, United Arab Emirates"
    assert job.employment_type == "Contract"


def test_collect_eightfold_paginates_and_deduplicates() -> None:
    url = "https://worley.eightfold.ai/api/apply/v2/jobs"
    page0 = {
        "count": 2,
        "positions": [
            {
                "id": 101,
                "name": "Principal Piping Engineer",
                "locations": ["Navi Mumbai, Maharashtra, India"],
                "canonicalPositionUrl": "/careers/job/101",
                "job_description": "<p>Piping stress and E3D review.</p>",
                "department": "Engineering",
                "t_create": 1796169600,
            }
        ],
    }
    page1 = {
        "count": 2,
        "positions": [
            {
                "id": 102,
                "name": "SP3D Piping Designer",
                "locations": ["Houston, TX, United States"],
                "canonicalPositionUrl": "/careers/job/102",
                "job_description": "<p>SmartPlant 3D layout.</p>",
                "department": "Design",
                "t_create": 1796169600,
            }
        ],
    }
    client = FakeClient({url: [json_response(url, page0), json_response(url, page1)]})
    result = collect_eightfold(
        spec_for(
            "eightfold",
            base_url="https://worley.eightfold.ai",
            domain="worley.com",
            search_terms=["piping"],
            page_size=1,
        ),
        client,
    )

    assert len(result.jobs) == 2
    assert result.jobs[0].apply_url == "https://worley.eightfold.ai/careers/job/101"
    assert result.jobs[1].location == "Houston, TX, United States"


def test_detect_source_emits_native_ashby_workable_eightfold() -> None:
    ashby = detect_source("Acme EPC", "https://jobs.ashbyhq.com/acme-epc")
    workable = detect_source("Acme EPC", "https://apply.workable.com/acme-epc/")
    eightfold = detect_source("Worley", "https://worley.eightfold.ai/careers")

    assert ashby is not None and ashby.platform == "ashby"
    assert ashby.source["type"] == "ashby"
    assert workable is not None and workable.platform == "workable"
    assert workable.source["type"] == "workable"
    assert eightfold is not None and eightfold.platform == "eightfold"
    assert eightfold.source["type"] == "eightfold"
