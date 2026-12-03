from __future__ import annotations

from collections.abc import Callable

from ..source_config import SourceSpec
from .ashby import collect_ashby
from .common import CollectionResult
from .eightfold import collect_eightfold
from .greenhouse import collect_greenhouse
from .http_client import HttpClient
from .lever import collect_lever
from .oracle_hcm import collect_oracle_hcm
from .public_html_secure import collect_public_html
from .public_notice_adaptive import collect_public_notice_adaptive
from .rss import collect_rss
from .sitemap import collect_sitemap
from .smartrecruiters import collect_smartrecruiters
from .workable import collect_workable
from .workday import collect_workday

Collector = Callable[[SourceSpec, HttpClient], CollectionResult]

COLLECTORS: dict[str, Collector] = {
    "ashby": collect_ashby,
    "eightfold": collect_eightfold,
    "greenhouse": collect_greenhouse,
    "lever": collect_lever,
    "oracle_hcm": collect_oracle_hcm,
    "public_notice": collect_public_notice_adaptive,
    "smartrecruiters": collect_smartrecruiters,
    "rss": collect_rss,
    "workable": collect_workable,
    "workday": collect_workday,
}

__all__ = [
    "COLLECTORS",
    "CollectionResult",
    "Collector",
    "collect_public_html",
    "collect_public_notice_adaptive",
    "collect_sitemap",
]
