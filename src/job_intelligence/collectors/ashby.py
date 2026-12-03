from __future__ import annotations

from ..models import JobRecord
from ..source_config import SourceSpec
from .common import CollectionResult, EvidenceArtifact, html_to_text, join_nonempty, json_bytes
from .http_client import HttpClient


def collect_ashby(spec: SourceSpec, client: HttpClient) -> CollectionResult:
    board_name = spec.require_text("board_name")
    url = f"https://api.ashbyhq.com/posting-api/job-board/{board_name}"
    response = client.get(url, params={"includeCompensation": "true"})
    payload = response.json()
    raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    if not isinstance(raw_jobs, list):
        raise ValueError(f"source {spec.source_id!r} returned invalid Ashby jobs data")

    max_items = spec.limit_option("max_items", 0)
    jobs: list[JobRecord] = []
    for item in (raw_jobs if max_items is None else raw_jobs[:max_items]):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        if not title:
            continue
        primary_location = str(item.get("location", "")).strip()
        secondary = [
            str(entry.get("location", "")).strip()
            for entry in item.get("secondaryLocations", []) or []
            if isinstance(entry, dict)
        ]
        location = join_nonempty((primary_location, *secondary))
        description = str(item.get("descriptionPlain", "")).strip() or html_to_text(
            str(item.get("descriptionHtml", ""))
        )
        apply_url = str(item.get("applyUrl") or item.get("jobUrl") or "").strip()
        source_url = str(item.get("jobUrl") or apply_url or response.url).strip()
        compensation = item.get("compensation")
        salary_text = (
            str(compensation.get("compensationTierSummary", "")).strip()
            if isinstance(compensation, dict)
            else ""
        )
        skills_text = join_nonempty(
            (item.get("department"), item.get("team")),
            "; ",
        )
        employment_type = str(item.get("employmentType", "")).strip()
        jobs.append(
            JobRecord(
                title=title,
                company=spec.company,
                location=location,
                description=description,
                apply_url=apply_url,
                source_url=source_url,
                source_name=spec.name,
                published_at=str(item.get("publishedAt", "")).strip(),
                job_type=employment_type,
                employment_type=employment_type,
                salary_text=salary_text,
                skills_text=skills_text,
            )
        )

    return CollectionResult(
        jobs=jobs,
        evidence=[
            EvidenceArtifact(
                source_url=response.url,
                content_type=response.headers.get("content-type", "application/json"),
                body=json_bytes(payload),
                status_code=response.status_code,
                suffix=".json",
            )
        ],
    )
