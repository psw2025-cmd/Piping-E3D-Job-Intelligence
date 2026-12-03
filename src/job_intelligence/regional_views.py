"""Generate India-all-cities and Global-by-country views from collected jobs."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from .local_shortlist import CLOSED, EXCLUDED_ROLE, ROLE, parse_date
from .normalization import load_profile_taxonomy, normalize_location


def _is_active_relevant(row: dict[str, Any]) -> bool:
    title = str(row.get("title") or "")
    if not ROLE.search(title) or EXCLUDED_ROLE.search(title):
        return False
    if CLOSED.search(str(row.get("description") or "")):
        return False
    status = str(row.get("application_status") or "").lower()
    if status in {"closed", "expired", "withdrawn", "rejected"}:
        return False
    closing = parse_date(row.get("closing_at"))
    return True if closing is None else closing.date() >= parse_date(
        str(row.get("last_seen_at") or "")
    ).date() if parse_date(str(row.get("last_seen_at") or "")) else True


def _resolve_city_country(row: dict[str, Any], taxonomy) -> tuple[str, str]:
    raw_loc = str(row.get("location") or "").strip()
    city = str(row.get("city") or "").strip()
    country = str(row.get("country") or "").strip()
    if raw_loc:
        norm_city, norm_country = normalize_location(raw_loc, taxonomy)
        city = norm_city or city
        country = norm_country or country
    return city, country


def build_regional_views(
    rows: list[dict[str, Any]],
    config_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    taxonomy = load_profile_taxonomy(config_dir)
    india_jobs: list[dict[str, Any]] = []
    by_country: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_urls: set[str] = set()

    for row in rows:
        if not _is_active_relevant(row):
            continue
        url = str(row.get("apply_url") or row.get("source_url") or "").strip()
        identity = str(row.get("canonical_url") or url).split("#")[0].rstrip("/")
        if identity and identity in seen_urls:
            continue
        if identity:
            seen_urls.add(identity)

        city, country = _resolve_city_country(row, taxonomy)
        item = {
            "company": str(row.get("company") or ""),
            "title": str(row.get("title") or ""),
            "location": str(row.get("location") or ""),
            "city": city,
            "country": country or "Unspecified",
            "published_at": str(row.get("published_at") or ""),
            "match_score": int(row.get("match_score") or 0),
            "apply_url": url,
            "source_name": str(row.get("source_name") or ""),
        }
        if country == "India":
            india_jobs.append(item)
        by_country[item["country"]].append(item)

    india_jobs.sort(
        key=lambda j: (-j["match_score"], j["city"], j["company"], j["title"])
    )
    for items in by_country.values():
        items.sort(
            key=lambda j: (-j["match_score"], j["city"], j["company"], j["title"])
        )
    return india_jobs, dict(sorted(by_country.items()))


def write_regional_views(
    rows: list[dict[str, Any]],
    output_dir: Path,
    config_dir: Path,
) -> None:
    india_jobs, by_country = build_regional_views(rows, config_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    (output_dir / "INDIA_ALL_CITIES.json").write_text(
        json.dumps({"count": len(india_jobs), "jobs": india_jobs}, indent=2) + "\n",
        encoding="utf-8",
    )
    india_lines = [
        "# India All-Cities Piping & E3D Jobs",
        "",
        f"Total active matching India roles: `{len(india_jobs)}`",
        "",
        "| City | Company | Role | Score | Posted | Apply |",
        "|---|---|---|---:|---|---|",
    ]
    for job in india_jobs:
        city_label = job["city"] or job["location"] or "India"
        apply_cell = f"[Open]({job['apply_url']})" if job["apply_url"] else "—"
        india_lines.append(
            f"| {city_label} | {job['company']} | {job['title']} | "
            f"{job['match_score']} | {job['published_at'] or 'Unknown'} | {apply_cell} |"
        )
    if not india_jobs:
        india_lines.append("| — | No India matches | — | 0 | — | — |")
    (output_dir / "INDIA_ALL_CITIES.md").write_text(
        "\n".join(india_lines) + "\n", encoding="utf-8"
    )

    total_global = sum(len(items) for items in by_country.values())
    (output_dir / "GLOBAL_ALL_COUNTRIES.json").write_text(
        json.dumps(
            {
                "country_count": len(by_country),
                "total_jobs": total_global,
                "countries": by_country,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    global_lines = [
        "# Global Piping & E3D Jobs by Country",
        "",
        f"Countries represented: `{len(by_country)}` | Total active matching roles: `{total_global}`",
        "",
    ]
    for country, items in by_country.items():
        global_lines.extend(
            [
                f"## {country} ({len(items)})",
                "",
                "| City / Location | Company | Role | Score | Posted | Apply |",
                "|---|---|---|---:|---|---|",
            ]
        )
        for job in items:
            loc = job["city"] or job["location"] or country
            apply_cell = f"[Open]({job['apply_url']})" if job["apply_url"] else "—"
            global_lines.append(
                f"| {loc} | {job['company']} | {job['title']} | "
                f"{job['match_score']} | {job['published_at'] or 'Unknown'} | {apply_cell} |"
            )
        global_lines.append("")
    if not by_country:
        global_lines.append("No matching global jobs collected.")
    (output_dir / "GLOBAL_ALL_COUNTRIES.md").write_text(
        "\n".join(global_lines) + "\n", encoding="utf-8"
    )
