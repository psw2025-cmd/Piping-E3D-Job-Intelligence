from __future__ import annotations

import json
import sys
from pathlib import Path

from job_intelligence.regional_views import write_regional_views

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from promote_discovered_sources import build_expansion_sources


def test_write_regional_views_creates_india_and_global_outputs(tmp_path: Path) -> None:
    config_dir = Path(__file__).resolve().parents[1] / "config"
    rows = [
        {
            "company": "RINA",
            "title": "Senior Piping Engineer",
            "location": "Mumbai, Maharashtra, India",
            "apply_url": "https://careers.rina.org/job/1",
            "match_score": 90,
            "published_at": "2026-11-28",
        },
        {
            "company": "Worley",
            "title": "Piping Designer",
            "location": "Vadodara, Gujarat, India",
            "apply_url": "https://jobs.worley.com/careers/job/2",
            "match_score": 80,
            "published_at": "2026-11-30",
        },
        {
            "company": "KBR",
            "title": "Lead Piping Engineer",
            "location": "Abu Dhabi, United Arab Emirates",
            "apply_url": "https://kbr.wd5.myworkdayjobs.com/job/3",
            "match_score": 95,
            "published_at": "2026-12-01",
        },
    ]

    write_regional_views(rows, tmp_path, config_dir)

    india = json.loads((tmp_path / "INDIA_ALL_CITIES.json").read_text(encoding="utf-8"))
    global_data = json.loads(
        (tmp_path / "GLOBAL_ALL_COUNTRIES.json").read_text(encoding="utf-8")
    )
    assert india["count"] == 2
    assert {j["city"] for j in india["jobs"]} == {"Mumbai", "Vadodara"}
    assert global_data["country_count"] == 2
    assert global_data["total_jobs"] == 3
    assert "United Arab Emirates" in global_data["countries"]
    assert "India" in global_data["countries"]


def test_build_expansion_sources_promotes_verified_batches(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    out_path = tmp_path / "sources.expansion.yaml"
    stats = build_expansion_sources(
        [
            root / "config" / "employer_registry.d" / "verified-discovery-batch-001.yaml",
            root / "config" / "employer_registry.d" / "google-verified-batch-001.yaml",
        ],
        root / "config" / "sources.yaml",
        out_path,
        live_verify=False,
    )
    assert stats["total"] >= 30
    assert stats["enabled"] == 0
    assert out_path.exists()
