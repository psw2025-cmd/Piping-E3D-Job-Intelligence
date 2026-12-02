from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import yaml

from job_intelligence.collection_runner import _extract_job_contact_email, _prepare_jobs
from job_intelligence.collectors.http_client import FetchedResponse, SafeHttpClient
from job_intelligence.collectors.sitemap import collect_sitemap
from job_intelligence.local_shortlist import build_shortlist
from job_intelligence.models import JobRecord
from job_intelligence.source_config import SourceSpec, load_source_config

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


class _FakeResponse:
    def __init__(
        self,
        url: str,
        status_code: int,
        body: bytes = b"{}",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.url = url
        self.status_code = status_code
        self._body = body
        self.headers = headers or {"content-type": "application/json"}
        self.is_redirect = False
        self.is_permanent_redirect = False

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size: int = 65_536):
        del chunk_size
        yield self._body

    def close(self) -> None:
        return None


class _RetrySession:
    def __init__(self, responses: list[_FakeResponse]) -> None:
        self.responses = list(responses)
        self.headers: dict[str, str] = {}
        self.trust_env = True
        self.calls = 0

    def get(self, url, **kwargs):
        del url, kwargs
        self.calls += 1
        return self.responses.pop(0)

    def post(self, url, **kwargs):
        del url, kwargs
        self.calls += 1
        return self.responses.pop(0)


def test_safe_http_client_retries_429_on_post_and_get(monkeypatch) -> None:
    monkeypatch.setattr(
        "job_intelligence.collectors.http_client._validate_resolved_host",
        lambda url: None,
    )
    slept: list[float] = []
    monkeypatch.setattr(
        "job_intelligence.collectors.http_client.time.sleep",
        lambda seconds: slept.append(seconds),
    )

    session = _RetrySession(
        [
            _FakeResponse(
                "https://kbr.wd5.myworkdayjobs.com/wday/cxs/kbr/KBR_Careers/jobs",
                429,
                headers={"retry-after": "1"},
            ),
            _FakeResponse(
                "https://kbr.wd5.myworkdayjobs.com/wday/cxs/kbr/KBR_Careers/jobs",
                200,
                body=b'{"jobPostings": [], "total": 0}',
            ),
        ]
    )
    client = SafeHttpClient(
        rate_limit_per_minute=600,
        max_retries=2,
        retry_backoff_seconds=0.1,
        max_retry_wait_seconds=5.0,
        session=session,  # type: ignore[arg-type]
    )
    response = client.post_json(
        "https://kbr.wd5.myworkdayjobs.com/wday/cxs/kbr/KBR_Careers/jobs",
        json_body={"limit": 20, "offset": 0, "searchText": "piping"},
    )
    assert response.status_code == 200
    assert session.calls == 2
    assert any(wait == 1.0 for wait in slept)


def test_sitemap_prioritizes_piping_urls_before_max_items() -> None:
    sitemap_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://jobs.example.com/jobs/finance-analyst-1</loc></url>
      <url><loc>https://jobs.example.com/jobs/hr-coordinator-2</loc></url>
      <url><loc>https://jobs.example.com/jobs/senior-piping-e3d-designer-3</loc></url>
    </urlset>
    """
    job_html = b"""<html><head><script type="application/ld+json">
    {"@context": "https://schema.org", "@type": "JobPosting",
     "title": "Senior Piping E3D Designer",
     "description": "AVEVA E3D piping layout role in Navi Mumbai",
     "jobLocation": {"@type": "Place", "address": {"addressLocality": "Navi Mumbai", "addressCountry": "IN"}}}
    </script></head><body></body></html>"""

    class _FakeClient:
        user_agent = "test-agent"

        def __init__(self) -> None:
            self.fetched: list[str] = []

        def get(self, url: str, *, params=None, allowed_statuses=None):
            del params, allowed_statuses
            self.fetched.append(url)
            if url.endswith("/robots.txt"):
                return FetchedResponse(url=url, status_code=404, headers={}, content=b"")
            if url.endswith("/sitemap.xml"):
                return FetchedResponse(
                    url=url,
                    status_code=200,
                    headers={"content-type": "application/xml"},
                    content=sitemap_xml,
                )
            return FetchedResponse(
                url=url,
                status_code=200,
                headers={"content-type": "text/html"},
                content=job_html,
            )

    spec = SourceSpec(
        source_id="fake_sitemap",
        name="Fake Sitemap",
        source_type="sitemap",
        company="Example EPC",
        enabled=True,
        options={
            "url": "https://jobs.example.com/sitemap.xml",
            "job_url_patterns": ["/jobs/"],
            "max_items": 1,
            "max_sitemaps": 5,
        },
    )
    client = _FakeClient()
    result = collect_sitemap(spec, client, respect_robots_txt=True)
    assert len(result.jobs) == 1
    assert result.jobs[0].title == "Senior Piping E3D Designer"
    assert "https://jobs.example.com/jobs/senior-piping-e3d-designer-3" in client.fetched
    assert "https://jobs.example.com/jobs/finance-analyst-1" not in client.fetched


def test_local_shortlist_includes_similar_piping_positions() -> None:
    now = datetime(2026, 12, 2, tzinfo=UTC)
    rows = [
        {
            "company": "Tecnimont",
            "title": "Smart 3D Administrator",
            "location": "Airoli, Navi Mumbai",
            "apply_url": "https://careers.tecnimont.in/jobs/1",
            "match_score": 75,
        },
        {
            "company": "Assystem",
            "title": "Senior Pipe Stress Engineer (CAESAR II)",
            "location": "Mumbai",
            "apply_url": "https://careers.assystem.com/jobs/2",
            "match_score": 80,
        },
        {
            "company": "EPC Co",
            "title": "Pipe Support Designer",
            "location": "Thane",
            "apply_url": "https://example.com/jobs/3",
            "match_score": 70,
        },
    ]
    shortlist = build_shortlist(rows, CONFIG_DIR, now=now)
    assert len(shortlist) == 3
    assert {item["title"] for item in shortlist} == {
        "Smart 3D Administrator",
        "Senior Pipe Stress Engineer (CAESAR II)",
        "Pipe Support Designer",
    }


def test_prepare_jobs_extracts_public_hr_email_from_description() -> None:
    assert (
        _extract_job_contact_email(
            "Do not reply to noreply@epc.com. Send CV to careers.india@epc.com or info@epc.com."
        )
        == "careers.india@epc.com"
    )
    spec = SourceSpec(
        source_id="test_src",
        name="Test Source",
        source_type="public_html",
        company="Example EPC",
        enabled=True,
        options={},
    )
    job = JobRecord(
        title="Senior Piping Stress Engineer",
        company="Example EPC",
        location="Navi Mumbai",
        description="Apply by emailing hr.mumbai@example-epc.com with CAESAR II experience.",
        apply_url="https://example-epc.com/jobs/101",
    )
    _prepare_jobs(spec, [job], CONFIG_DIR)
    assert job.recruiter_email == "hr.mumbai@example-epc.com"
    assert job.contact_confidence == "PUBLIC_UNVERIFIED"
    assert job.contact_source_url == "https://example-epc.com/jobs/101"
    assert job.normalized_role == "Piping Stress Engineer"


def test_configs_validate_with_direct_hr_group_and_workday_pacing() -> None:
    source_config = load_source_config(CONFIG_DIR / "sources.yaml")
    by_id = {source.source_id: source for source in source_config.sources}
    assert by_id["kbr_workday"].int_option("rate_limit_per_minute", 30) <= 15
    assert by_id["atkinsrealis_workday"].int_option("rate_limit_per_minute", 30) <= 15

    gmail_cfg = yaml.safe_load(
        (CONFIG_DIR / "gmail_query_groups.yaml").read_text(encoding="utf-8")
    )
    group_ids = {group["id"] for group in gmail_cfg["query_groups"]}
    assert "direct_hr_and_consultancies" in group_ids
