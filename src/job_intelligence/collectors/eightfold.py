from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

from ..models import JobRecord
from ..source_config import SourceSpec
from .common import CollectionResult, EvidenceArtifact, html_to_text, join_nonempty, json_bytes
from .http_client import HttpClient


def _timestamp_to_iso(value: Any) -> str:
    if isinstance(value, int | float) and value > 0:
        return datetime.fromtimestamp(float(value), UTC).replace(microsecond=0).isoformat()
    return str(value or "").strip()


def collect_eightfold(spec: SourceSpec, client: HttpClient) -> CollectionResult:
    base_url = spec.require_text("base_url").rstrip("/")
    domain = spec.require_text("domain")
    endpoint = f"{base_url}/api/apply/v2/jobs"
    search_terms = spec.text_list_option("search_terms") or (
        "piping",
        "e3d",
        "pdms",
        "sp3d",
        "plant layout",
    )
    max_items = spec.limit_option("max_items", 0)
    max_pages = spec.limit_option("max_pages", 0)
    page_size = min(spec.int_option("page_size", 20), 100)

    jobs: list[JobRecord] = []
    evidence: list[EvidenceArtifact] = []
    warnings: list[str] = []
    seen_ids: set[str] = set()
    seen_pages: set[str] = set()
    pages_fetched = 0

    for search_term in search_terms:
        start = 0
        while max_items is None or len(jobs) < max_items:
            if max_pages is not None and pages_fetched >= max_pages:
                warnings.append(
                    f"Eightfold scan stopped at configured max_pages={max_pages}"
                )
                return CollectionResult(jobs=jobs, evidence=evidence, warnings=warnings)

            response = client.get(
                endpoint,
                params={
                    "domain": domain,
                    "query": search_term,
                    "start": start,
                    "num": page_size,
                },
            )
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError(
                    f"source {spec.source_id!r} returned invalid Eightfold response"
                )
            positions = payload.get("positions", [])
            if not isinstance(positions, list):
                raise ValueError(
                    f"source {spec.source_id!r} returned invalid Eightfold positions"
                )
            page_bytes = json_bytes(payload)
            evidence.append(
                EvidenceArtifact(
                    source_url=response.url,
                    content_type=response.headers.get("content-type", "application/json"),
                    body=page_bytes,
                    status_code=response.status_code,
                    suffix=".json",
                )
            )
            pages_fetched += 1
            if not positions:
                break

            fingerprint = hashlib.sha256(
                f"{search_term}|{start}|{page_bytes.hex()}".encode()
            ).hexdigest()
            page_ids = [
                str(p.get("id") or p.get("canonicalPositionUrl") or p.get("name") or "")
                for p in positions
                if isinstance(p, dict)
            ]
            ids_fingerprint = hashlib.sha256(
                f"{search_term}|{'|'.join(page_ids)}".encode()
            ).hexdigest()
            if ids_fingerprint in seen_pages or fingerprint in seen_pages:
                break
            seen_pages.add(ids_fingerprint)

            for pos in positions:
                if not isinstance(pos, dict):
                    continue
                pos_id = str(pos.get("id") or pos.get("canonicalPositionUrl") or "").strip()
                if pos_id and pos_id in seen_ids:
                    continue
                if pos_id:
                    seen_ids.add(pos_id)

                title = str(pos.get("name") or pos.get("title") or "").strip()
                if not title:
                    continue
                raw_locations = pos.get("locations")
                if isinstance(raw_locations, list) and raw_locations:
                    location = join_nonempty(raw_locations)
                else:
                    location = str(pos.get("location", "")).strip()

                raw_url = str(
                    pos.get("canonicalPositionUrl") or pos.get("url") or ""
                ).strip()
                apply_url = urljoin(f"{base_url}/", raw_url) if raw_url else ""
                description = html_to_text(
                    str(pos.get("job_description") or pos.get("description") or "")
                )
                work_mode = str(pos.get("work_location_option", "")).strip()
                department = str(pos.get("department", "")).strip()
                jobs.append(
                    JobRecord(
                        title=title,
                        company=spec.company,
                        location=location,
                        description=description,
                        apply_url=apply_url,
                        source_url=apply_url or response.url,
                        source_name=spec.name,
                        published_at=_timestamp_to_iso(
                            pos.get("t_create") or pos.get("posted_at")
                        ),
                        job_type=work_mode,
                        skills_text=department,
                    )
                )
                if max_items is not None and len(jobs) >= max_items:
                    break

            total_count = payload.get("count")
            start += len(positions)
            if (isinstance(total_count, int) and start >= total_count) or len(positions) < page_size:
                break

        if max_items is not None and len(jobs) >= max_items:
            break

    return CollectionResult(jobs=jobs, evidence=evidence, warnings=warnings)
