from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from job_intelligence.source_config import load_source_config
from job_intelligence.source_discovery import (
    JOB_URL_HINTS,
    DiscoveryRecord,
    _source_id,
    _source_identity,
    detect_source,
    probe_record,
)


def _sitemap_record(company: str, url: str) -> DiscoveryRecord:
    host = (urlsplit(url).hostname or "").lower()
    return DiscoveryRecord(
        company=company,
        platform="schema_org_sitemap",
        evidence_url=url,
        source={
            "id": _source_id(company, "sitemap", url),
            "name": f"{company} official JobPosting sitemap",
            "type": "sitemap",
            "company": company,
            "url": url,
            "allowed_domains": [host],
            "job_url_patterns": list(JOB_URL_HINTS[:4]),
            "enabled": False,
            "profile_filter": True,
            "timeout_seconds": 30,
            "rate_limit_per_minute": 10,
            "max_items": 0,
            "max_sitemaps": 0,
            "deny_on_robots_error": True,
        },
    )


def build_expansion_sources(
    registry_paths: list[Path],
    base_sources_path: Path,
    output_path: Path,
    *,
    live_verify: bool = False,
) -> dict[str, int]:
    base = yaml.safe_load(base_sources_path.read_text(encoding="utf-8")) or {}
    existing_sources = base.get("sources", []) if isinstance(base, dict) else []
    existing_identities = {
        _source_identity(source)
        for source in existing_sources
        if isinstance(source, dict)
    }
    existing_ids = {
        str(source.get("id", ""))
        for source in existing_sources
        if isinstance(source, dict)
    }

    candidates: list[dict[str, Any]] = []
    seen_identities: set[tuple[str, str]] = set(existing_identities)
    seen_ids: set[str] = set(existing_ids)
    verified_count = 0

    for reg_path in registry_paths:
        if not reg_path.exists():
            continue
        payload = yaml.safe_load(reg_path.read_text(encoding="utf-8")) or {}
        employers = payload.get("employers", []) if isinstance(payload, dict) else []
        if not isinstance(employers, list):
            continue
        for entry in employers:
            if not isinstance(entry, dict):
                continue
            company = str(entry.get("company", "")).strip()
            url = str(
                entry.get("public_job_url") or entry.get("official_careers_url") or ""
            ).strip()
            ats_type = str(entry.get("ats_type", "")).strip().lower()
            if not company or not url.startswith(("http://", "https://")):
                continue

            record: DiscoveryRecord | None = None
            if ats_type == "schema_org_sitemap" or url.lower().endswith(".xml"):
                record = _sitemap_record(company, url)
            else:
                record = detect_source(company, url)
            if record is None:
                continue

            identity = _source_identity(record.source)
            src_id = str(record.source.get("id", ""))
            if identity in seen_identities or src_id in seen_ids:
                continue
            seen_identities.add(identity)
            seen_ids.add(src_id)

            if live_verify:
                record.source["enabled"] = True
                probed = probe_record(record)
                if probed.probe_status == "pass":
                    probed.source["enabled"] = True
                    verified_count += 1
                else:
                    probed.source["enabled"] = False
                candidates.append(probed.source)
            else:
                record.source["enabled"] = False
                candidates.append(record.source)

    output_payload = {
        "sources": candidates,
        "policy": {
            "respect_robots_txt": True,
            "skip_login_required_pages": True,
            "bypass_captcha": False,
            "use_rotating_proxies": False,
            "retain_source_evidence": True,
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        yaml.safe_dump(output_payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    load_source_config(output_path)
    return {"total": len(candidates), "enabled": verified_count}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Promote discovered employer registries into config/sources.expansion.yaml."
    )
    parser.add_argument(
        "--registry",
        action="append",
        default=[],
        help="Registry YAML file to scan (defaults to employer_registry.d/*.yaml and employer_registry.yaml).",
    )
    parser.add_argument("--base-sources", default="config/sources.yaml")
    parser.add_argument("--output", default="config/sources.expansion.yaml")
    parser.add_argument(
        "--live-verify",
        action="store_true",
        help="Run live probe_record on each candidate and enable passing sources.",
    )
    args = parser.parse_args()

    if args.registry:
        registries = [Path(p) for p in args.registry]
    else:
        registries = sorted(Path("config/employer_registry.d").glob("*.yaml")) + [
            Path("config/employer_registry.yaml")
        ]

    stats = build_expansion_sources(
        registries,
        Path(args.base_sources),
        Path(args.output),
        live_verify=args.live_verify,
    )
    print(
        f"PASS: wrote {stats['total']} expansion sources to {args.output} "
        f"(enabled={stats['enabled']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
