"""Read UKG Ready career pages (formerly Kronos Workforce Ready; ``saashr.com``, ``mykronos.com``).

Not the same product as UKG Pro (:mod:`dustpan.adapters.ukg`). A row's Link is
the careers page as the company links it::

    https://secure4.saashr.com/ta/6162827.careers?CareersSearch
    https://prd01-hcm01.prd.mykronos.com/ta/6114092.careers?CareersSearch

The number is the company's id. The page reads its list from
``/ta/rest/ui/recruitment/companies/|<id>/job-requisitions`` on the same host,
plain JSON, paged by ``offset`` (a page number, from 1) and ``size`` until ``_paging.total``. A Link that
carries ``ein_id`` (one legal entity of a company with several) has it sent along.

Each requisition's ``id`` is the stable key; its page is the careers page with
``ShowJob=<id>``. ``location`` gives city and state, and the opening of the
description that comes with the list is kept as the description.
"""
from __future__ import annotations

import logging
import re
from typing import Dict, List, Tuple
from urllib.parse import urlsplit

from ..models import Posting
from .base import adapter, first, format_place, get, paged, query

logger = logging.getLogger(__name__)

NAME = "ukgready"
PAGE_SIZE = 100
MAX_PAGES = 40
_HOSTS = ("saashr.com", "mykronos.com", "entertimeonline.com")
# A company is known by its number or by a short name ("/ta/Acme.careers").
_COMPANY = re.compile(r"/ta/([\w-]+)\.careers", re.IGNORECASE)


def company_request(url: str) -> Tuple[str, str, Dict[str, str]]:
    """Return ``(host root, company id, extra parameters)`` for a careers page *url*.

    Raises:
        ValueError: If *url* is not a UKG Ready careers page.
    """
    parts = urlsplit(url)
    match = _COMPANY.search(parts.path)
    if not match or not parts.netloc.lower().endswith(_HOSTS):
        raise ValueError(f"Not a UKG Ready careers URL: {url}")
    ein = first(query(url), "ein_id")
    return f"https://{parts.netloc.lower()}", match.group(1), ({"ein_id": ein} if ein else {})


def location(requisition: dict) -> str:
    """Return a requisition's "City, ST"."""
    place = requisition.get("location") or {}
    if not place.get("city") and not place.get("state"):
        return ""
    country = place.get("country") or ""
    return format_place(place.get("city"), place.get("state"), "United States" if country in ("USA", "US", "") else country)


@adapter(NAME)
def fetch(url: str, arg: str = "") -> List[Posting]:
    """Return the requisitions a UKG Ready careers page lists, across all pages."""
    root, company, extra = company_request(url)
    api = f"{root}/ta/rest/ui/recruitment/companies/%7C{company}/job-requisitions"
    page_url = f"{root}/ta/{company}.careers?ShowJob={{id}}" + (f"&ein_id={extra['ein_id']}" if extra else "")
    total: Dict[str, int] = {}

    def fetch_page(page: int) -> List[Posting]:
        if "count" in total and page * PAGE_SIZE >= total["count"]:
            return []
        # Despite its name, ``offset`` is the page number, counted from 1.
        body = get(api, params={"offset": page + 1, "size": PAGE_SIZE, **extra}).json()
        total["count"] = int((body.get("_paging") or {}).get("total") or 0)
        return [
            Posting(f"{NAME}:{r['id']}", " ".join(str(r["job_title"]).split()), location(r),
                    page_url.format(id=r["id"]), " ".join(str(r.get("job_description") or "").split()))
            for r in body.get("job_requisitions") or [] if r.get("id") and r.get("job_title")
        ]

    postings = paged(fetch_page, max_pages=MAX_PAGES)
    if total.get("count", 0) > len(postings):
        logger.warning("%s lists %d requisitions; read %d", url, total["count"], len(postings))
    return postings
