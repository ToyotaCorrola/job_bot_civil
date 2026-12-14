"""Read UKG Pro Recruiting job boards (``recruiting.ultipro.com``) from the board's own search.

Many mid-size engineering firms and public authorities use UKG (formerly
UltiPro). A row's Link is the board itself::

    https://recruiting.ultipro.com/<TENANT>/JobBoard/<board id>/
    https://recruiting2.ultipro.com/<TENANT>/JobBoard/<board id>/?q=intern
    https://<company>.rec.pro.ukg.net/<TENANT>/JobBoard/<board id>/

The page fills its list by POSTing a search to ``JobBoardView/LoadSearchResults``
under that URL; this does the same, ``Top``/``Skip`` paging until ``totalCount``.
The Link's ``q`` is sent as the search text (it matches titles and descriptions).
A company with several boards (one per subsidiary) needs one Link per board,
joined with ``->`` as usual.

Each opportunity's ``Id`` is the stable key, and its page is
``OpportunityDetail?opportunityId=<Id>`` under the board. Its ``Locations`` give
a city and state each; all are kept, ``;``-separated ("Portland, ME; Boston,
MA"), so a posting open in several offices can be matched to any of them. The
``BriefDescription`` that comes with the list is kept as the description.
"""
from __future__ import annotations

import logging
import re
from typing import Dict, List
from urllib.parse import quote

from ..models import Posting
from .base import adapter, first, format_place, paged, post, query

logger = logging.getLogger(__name__)

NAME = "ukg"
PAGE_SIZE = 50
MAX_PAGES = 40
# Offices kept per posting; the rest are counted ("+3").
MAX_PLACES = 12
_BOARD = re.compile(r"^(https://(?:recruiting\d*\.ultipro\.com|[\w-]+\.rec\.pro\.ukg\.net)/[^/?#]+/JobBoard/[0-9a-fA-F-]{36})",
                    re.IGNORECASE)


def board_base(url: str) -> str:
    """Return the board's root URL, with a trailing slash.

    Raises:
        ValueError: If *url* is not a UKG job board.
    """
    match = _BOARD.match(url.strip())
    if not match:
        raise ValueError(f"Not a UKG job board URL: {url}")
    return match.group(1) + "/"


def search_body(text: str, skip: int) -> dict:
    """Return the search the board page itself sends for *text*, starting at *skip*."""
    return {
        "opportunitySearch": {
            "Top": PAGE_SIZE, "Skip": skip, "QueryString": text,
            "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}],
            "Filters": [],
        },
        "matchCriteria": {"PreferredJobs": [], "Educations": [], "LicenseAndCertifications": [], "Skills": [],
                          "hasNoLicenses": False, "SkippedSkills": []},
    }


def location(opportunity: dict) -> str:
    """Return an opportunity's offices as "City, ST", ``;``-separated, counting those past :data:`MAX_PLACES`."""
    names: List[str] = []
    for place in opportunity.get("Locations") or []:
        address = place.get("Address") or {}
        state, country = address.get("State") or {}, address.get("Country") or {}
        name = format_place(address.get("City"), state.get("Code") or state.get("Name"),
                            country.get("Name") or country.get("Code") or "")
        name = name or " ".join(str(place.get("LocalizedDescription") or place.get("LocalizedName") or "").split())
        if name and name not in names:
            names.append(name)
    shown = "; ".join(names[:MAX_PLACES])
    return shown + (f" +{len(names) - MAX_PLACES}" if len(names) > MAX_PLACES else "")


@adapter(NAME)
def fetch(url: str, arg: str = "") -> List[Posting]:
    """Return the postings a UKG job board lists, across all pages."""
    base = board_base(url)
    text = first(query(url), "q")
    total: Dict[str, int] = {}

    def fetch_page(page: int) -> List[Posting]:
        skip = page * PAGE_SIZE
        if "count" in total and skip >= total["count"]:
            return []
        body = post(base + "JobBoardView/LoadSearchResults", json=search_body(text, skip)).json()
        total["count"] = int(body.get("totalCount") or 0)
        return [
            Posting(f"{NAME}:{o['Id']}", " ".join(str(o.get("Title") or "").split()), location(o),
                    f"{base}OpportunityDetail?opportunityId={quote(str(o['Id']))}",
                    " ".join(str(o.get("BriefDescription") or "").split()))
            for o in body.get("opportunities") or [] if o.get("Id") and o.get("Title")
        ]

    postings = paged(fetch_page, max_pages=MAX_PAGES)
    if total.get("count", 0) > len(postings):
        logger.warning("%s lists %d postings; read %d", url, total["count"], len(postings))
    return postings
