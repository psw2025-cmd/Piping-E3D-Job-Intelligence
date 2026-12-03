from __future__ import annotations

from ..models import JobRecord
from ..source_config import SourceSpec
from .common import CollectionResult, EvidenceArtifact, html_to_text, join_nonempty, json_bytes
from .http_client import HttpClient


def collect_workable(spec: SourceSpec, client: HttpClient) -> CollectionResult:
    account = spec.require_text("account")
    url = f"https://apply.workable.com/api/v1/widget/accounts/{account}"
    response = client.get(url, params={"details": "true"})
    payload = response.json()
    raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
    if not isinstance(raw_jobs, list):
        raise ValueError(f"source {spec.source_id!r} returned invalid Workable jobs data")

    max_items = spec.limit_option("max_items", 0)
    jobs: list[JobRecord] = []
    for item in (raw_jobs if max_items is None else raw_jobs[:max_items]):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        if not title:
            continue
        loc = item.get("location")
        if isinstance(loc, dict):
            location = join_nonempty(
                (loc.get("city"), loc.get("region"), loc.get("country"))
            )
        else:
            location = join_nonempty(
                (item.get("city"), item.get("state"), item.get("country"))
            )
        description = html_to_text(str(item.get("description", "")))
        apply_url = str(item.get("url") or item.get("shortlink") or "").strip()
        employment_type = str(item.get("employment_type", "")).strip()
        jobs.append(
            JobRecord(
                title=title,
                company=spec.company,
                location=location,
                description=description,
                apply_url=apply_url,
                source_url=apply_url or response.url,
                source_name=spec.name,
                published_at=str(item.get("published_on", "")).strip(),
                job_type=employment_type,
                employment_type=employment_type,
                skills_text=str(item.get("department", "")).strip(),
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
