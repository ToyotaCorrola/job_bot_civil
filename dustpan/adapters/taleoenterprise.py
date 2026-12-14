"""Read Oracle Taleo Enterprise career sections (``<company>.taleo.net/careersection/…``).

Taleo Business Edition, the small-company product, is :mod:`dustpan.adapters.taleo`;
this is the enterprise one that large firms and state governments run (HDR,
the Commonwealth of Massachusetts). A row's Link is the career section's search
page, optionally with a keyword::

    https://hdr.taleo.net/careersection/ex/jobsearch.ftl?lang=en&keyword=intern

The page reads its list from ``/careersection/rest/jobboard/searchjobs`` with
the section's portal number, which is in the page's source; this sends the same
search, 25 postings a page, until ``pagingData.totalCount``. ``keyword``
searches titles and descriptions, so a row on a big board still wants a
``->FILTER:``. Boards here run to thousands of postings: give a keyword.

Each requisition's ``contestNo`` is the number its page is addressed by
(``jobdetail.ftl?job=<contestNo>``) and the stable key. Which column holds the
title and which the locations is said by the entry itself (``linkedColumn``,
``locationsColumns``); a location reads "United States-California-Los Angeles"
and is rewritten "Los Angeles, California". Several are kept ``;``-separated.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Tuple
from urllib.parse import urlsplit

from ..models import Posting
from .base import adapter, first, get, paged, post, query

logger = logging.getLogger(__name__)

NAME = "taleoenterprise"
PAGE_SIZE = 25
# 25 a page: 40 pages is 1,000 postings, more than a keyword search should return.
MAX_PAGES = 40
MAX_PLACES = 12
_SECTION = re.compile(r"/careersection/([^/]+)/", re.IGNORECASE)
_PORTAL = re.compile(r"portal(?:No)?['\"]?\s*[:=]\s*['\"]?(\d{6,})", re.IGNORECASE)
FILTERS = ("POSTING_DATE", "LOCATION", "JOB_FIELD", "ORGANIZATION")
ADVANCED = ("ORGANIZATION", "LOCATION", "JOB_FIELD", "JOB_NUMBER", "URGENT_JOB", "EMPLOYEE_STATUS", "STUDY_LEVEL",
            "WILL_TRAVEL", "JOB_SHIFT")


def section_request(url: str) -> Tuple[str, str, str]:
    """Return ``(site root, career section, keyword)`` for a search page *url*.

    Raises:
        ValueError: If *url* is not a Taleo Enterprise career section.
    """
    parts = urlsplit(url)
    match = _SECTION.search(parts.path)
    if not match or not parts.netloc.lower().endswith(".taleo.net"):
        raise ValueError(f"Not a Taleo Enterprise career section URL: {url}")
    return f"https://{parts.netloc.lower()}", match.group(1), first(query(url), "keyword")


def portal_number(html: str) -> str:
    """Return the career section's portal number from its search page.

    Raises:
        ValueError: If the page names none.
    """
    match = _PORTAL.search(html)
    if not match:
        raise ValueError("Taleo search page names no portal number")
    return match.group(1)


def search_body(keyword: str, page: int) -> dict:
    """Return the search the page itself sends for *keyword*, page *page* (from 1)."""
    return {
        "multilineEnabled": False,
        "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
        "fieldData": {"fields": {"KEYWORD": keyword, "LOCATION": "", "JOB_NUMBER": ""}, "valid": True},
        "filterSelectionParam": {"searchFilterSelections": [{"id": k, "selectedValues": []} for k in FILTERS]},
        "advancedSearchFiltersSelectionParam": {
            "searchFilterSelections": [{"id": k, "selectedValues": []} for k in ADVANCED]},
        "pageNo": page,
    }


def tidy_location(name: str) -> str:
    """Return "Country-State-City" as "City, State" (or "City, Country" outside the US)."""
    parts = [p.strip() for p in name.split("-") if p.strip()]
    if len(parts) >= 3:
        country, state, city = parts[0], parts[1], "-".join(parts[2:])
        return f"{city}, {state}" if country.lower() in ("united states", "us", "usa") else f"{city}, {country}"
    if len(parts) == 2:
        return parts[1] if parts[0].lower() in ("united states", "us", "usa") else f"{parts[1]}, {parts[0]}"
    return name.strip()


def location(entry: dict) -> str:
    """Return a requisition's locations, ``;``-separated, counting those past :data:`MAX_PLACES`."""
    columns = entry.get("column") or []
    names: List[str] = []
    for index in entry.get("locationsColumns") or []:
        raw = columns[index] if index < len(columns) else ""
        try:
            found = json.loads(raw)
        except (TypeError, ValueError):
            found = [raw]
        for name in found if isinstance(found, list) else [found]:
            name = tidy_location(str(name))
            if name and name not in names:
                names.append(name)
    shown = "; ".join(names[:MAX_PLACES])
    return shown + (f" +{len(names) - MAX_PLACES}" if len(names) > MAX_PLACES else "")


def parse(body: dict, root: str, section: str) -> List[Posting]:
    """Return the postings of one search response."""
    postings = []
    for entry in body.get("requisitionList") or []:
        columns = entry.get("column") or []
        linked = entry.get("linkedColumn") or 0
        title = " ".join(str(columns[linked] if linked < len(columns) else "").split())
        key = entry.get("contestNo") or entry.get("jobId")
        if not key or not title:
            continue
        postings.append(Posting(f"{NAME}:{key}", title, location(entry),
                                f"{root}/careersection/{section}/jobdetail.ftl?job={key}"))
    return postings


@adapter(NAME)
def fetch(url: str, arg: str = "") -> List[Posting]:
    """Return the postings a Taleo Enterprise career section's search returns, across all pages."""
    root, section, keyword = section_request(url)
    portal = portal_number(get(f"{root}/careersection/{section}/jobsearch.ftl", params={"lang": "en"}).text)
    api = f"{root}/careersection/rest/jobboard/searchjobs"
    total: Dict[str, int] = {}

    def fetch_page(page: int) -> List[Posting]:
        if "count" in total and page * PAGE_SIZE >= total["count"]:
            return []
        body = post(api, params={"lang": "en", "portal": portal}, json=search_body(keyword, page + 1),
                    headers={"Content-Type": "application/json", "tz": "GMT-05:00", "tzname": "America/New_York"}).json()
        total["count"] = int((body.get("pagingData") or {}).get("totalCount") or 0)
        return parse(body, root, section)

    postings = paged(fetch_page, max_pages=MAX_PAGES)
    # The service's total counts a few postings it then leaves out of the pages, so a
    # small gap is normal; a large one means the page limit cut the list short.
    if total.get("count", 0) - len(postings) > max(3, total.get("count", 0) // 10):
        logger.warning("%s lists %d postings; read %d (give the Link a keyword)", url, total["count"], len(postings))
    return postings
