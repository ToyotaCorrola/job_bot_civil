"""Read NEOGOV career sites (``governmentjobs.com/careers/<agency>``), which most public agencies use.

Cities, counties, transit agencies and water districts (BART, LA Metro, MBTA,
EBMUD, Maryland DOT, the City of Los Angeles…) post through NEOGOV. A row's
Link is the agency's page::

    https://www.governmentjobs.com/careers/<agency>
    https://www.governmentjobs.com/careers/<agency>?keyword=intern

The page fills its list from ``/careers/home/index?agency=<agency>&page=N``,
which answers a plain request with the list's HTML, ten postings a page. The
Link's query parameters are sent along (``keyword`` searches titles and
descriptions; ``department[0]=…`` and ``category[0]=…`` narrow as the page's
own filters do), and pages are read until one comes back empty.

Each posting's ``data-job-id`` is the stable key and its title links to its
page. The location NEOGOV shows is whatever the agency typed, often without a
state ("10 Park Plaza, Boston"); an agency is local, so the row can name its
home as the adapter's argument, ``@neogov:Boston, MA``, which is used whenever
the posting's own location names no US state. The list's opening lines of each
description are kept as the description.
"""
from __future__ import annotations

import logging
import re
from typing import List, Tuple
from urllib.parse import unquote, urljoin, urlsplit

from ..models import Posting
from .base import US_STATES, adapter, get, paged, query, soup, text

logger = logging.getLogger(__name__)

NAME = "neogov"
SITE = "https://www.governmentjobs.com"
LIST = SITE + "/careers/home/index"
# Ten postings a page; 80 pages is more than any agency board holds.
MAX_PAGES = 80
PAGE_DELAY = 0.3
# Paging and sorting are this module's job.
DROPPED = {"page", "pagetype", "sort", "isdescendingsort", "agency"}
_STATE = re.compile(r",\s*(?:" + "|".join(sorted(US_STATES, key=len, reverse=True)) + r")\b(?:\s+\d{5})?"
                    r"|,\s*(?:" + "|".join(re.escape(n) for n in US_STATES.values()) + r")\b", re.IGNORECASE)


def agency_request(url: str) -> Tuple[str, List[Tuple[str, str]]]:
    """Return the agency a career-site *url* names and the filters its query asks for.

    Raises:
        ValueError: If *url* is not a NEOGOV career site.
    """
    parts = urlsplit(url)
    segments = [unquote(s) for s in parts.path.split("/") if s]
    if not parts.netloc.lower().endswith("governmentjobs.com") or len(segments) < 2 or segments[0].lower() != "careers":
        raise ValueError(f"Not a NEOGOV career site URL: {url}")
    params = [(key, value) for key, values in query(url).items() if key.lower() not in DROPPED
              for value in values if value]
    return segments[1], params


# An agency's own area rather than a town: "County of San Diego, CA", "Pasadena City Hall, CA",
# "Various locations throughout Baltimore County, MD", "California 90017, CA".
_AREA = re.compile(r"\b(?:county of|city of|throughout|various|multiple|metropolitan area|city hall|city yards?)\b|\b\d{5},\s*[A-Z]{2}$",
                   re.IGNORECASE)


def location(shown: str, home: str = "") -> str:
    """Return a posting's location: what the agency typed, or *home* when that names no US state or only the agency's area."""
    shown = " ".join(shown.split())
    if home and (not _STATE.search(shown) or _AREA.search(shown)):
        return home
    return shown


def parse(html: str, home: str = "") -> List[Posting]:
    """Return the postings on one page of a NEOGOV list."""
    postings = []
    for item in soup(html).select("li.list-item[data-job-id]"):
        link = item.select_one("a.item-details-link")
        if link is None:
            continue
        meta = item.select_one("ul.list-meta li")
        entry = item.select_one(".list-entry")
        postings.append(Posting(
            f"{NAME}:{item['data-job-id']}", text(link), location(text(meta) if meta else "", home),
            urljoin(SITE, link.get("href", "")), text(entry) if entry else ""))
    return postings


@adapter(NAME)
def fetch(url: str, arg: str = "") -> List[Posting]:
    """Return the postings a NEOGOV career site lists, across all pages."""
    agency, filters = agency_request(url)
    home = " ".join(arg.split())

    def fetch_page(page: int) -> List[Posting]:
        # Sorted by title: the newest-first order is not stable from page to page,
        # so some postings would be read twice and others missed.
        params = [("agency", agency), ("sort", "PositionTitle"), ("isDescendingSort", "false"), *filters,
                  ("page", str(page + 1))]
        response = get(LIST, params=params, headers={"X-Requested-With": "XMLHttpRequest",
                                                     "Referer": f"{SITE}/careers/{agency}"})
        return parse(response.text, home)

    return paged(fetch_page, delay=PAGE_DELAY, max_pages=MAX_PAGES)
