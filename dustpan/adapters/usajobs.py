"""Read federal student jobs from the USAJOBS Search API.

The API (https://developer.usajobs.gov/api-reference/get-api-search) is free
but needs a key: request one at https://developer.usajobs.gov/apirequest/ and
set ``USAJOBS_API_KEY`` to it and ``USAJOBS_USER_AGENT_EMAIL`` to the address
it was issued to (the API wants that address as the ``User-Agent``). Without
both, ``@usajobs`` rows are skipped for the run and logged once; nothing fails.

A row's Link is either

* a USAJOBS search page, which is also what the email's "Apply Here" opens:
  ``https://www.usajobs.gov/search/results/?a=ARCE&hp=student``. Its short
  parameters are sent to the API under their API names: ``a`` (agency) and
  ``d`` (department) as ``Organization``, ``hp`` as ``HiringPath``, ``j`` as
  ``JobCategoryCode`` (the occupational series), ``k`` as ``Keyword``, ``l`` as
  ``LocationName`` and ``r`` as ``Radius``; or
* the API URL itself, ``https://data.usajobs.gov/api/search?Organization=ARCE&HiringPath=student``,
  whose parameters go to the API unchanged.

A parameter given several times is joined with ``;``, which the API reads as
"any of these". ``HiringPath=student`` selects Pathways internships and other
student appointments; the civil series are 0810 (civil), 0819 (environmental),
0801 (general engineering), 0802 (engineering technician), 0809 (construction
control), 0817 (survey technician), 0828 (construction analyst), 1315
(hydrology), and 0899 (engineering student trainee). Agency codes are listed at
https://data.usajobs.gov/api/codelist/agencysubelements.

The row's argument ``@usajobs:metros`` also sends the tier 1 and 2 metros of
``locations.json`` as ``LocationName`` with a radius, so the API itself leaves
out postings elsewhere. Without it the whole search is read and the location
filter (:mod:`dustpan.location_filter`) decides, which is the default because a
student search of one agency is small.

Each result's ``MatchedObjectId`` is the stable key and ``PositionURI`` its
page. A posting lists every duty station; up to :data:`MAX_PLACES` are kept,
``;``-separated ("Baltimore, Maryland; New York, New York +3"), so the location
filter can find one in scope. The qualification summary, job summary and duties
come with the list and are kept as the description, which is read for class
standing and degree fields and never stored.

Check rows before adding them to ``companies.csv``::

    python -m dustpan.adapters.usajobs discovery/usajobs-rows.csv
"""
from __future__ import annotations

import csv
import logging
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from ..models import Posting
from .base import adapter, get, query, requires_env

logger = logging.getLogger(__name__)

NAME = "usajobs"
API = "https://data.usajobs.gov/api/search"
HOST = "data.usajobs.gov"
KEY_ENV = "USAJOBS_API_KEY"
EMAIL_ENV = "USAJOBS_USER_AGENT_EMAIL"
requires_env(NAME, [KEY_ENV, EMAIL_ENV])

PAGE_SIZE = 500  # the API's maximum
MAX_PAGES = 20
# Duty stations kept per posting; the rest are counted ("+3").
MAX_PLACES = 30
# With ``@usajobs:metros``: how far from each metro's centre a posting may be, in miles.
METRO_RADIUS = 60
# The search page's short parameter names, as the API calls them.
SITE_PARAMS = {"a": "Organization", "d": "Organization", "hp": "HiringPath", "j": "JobCategoryCode",
               "k": "Keyword", "l": "LocationName", "r": "Radius"}
# Paging is this module's job.
DROPPED = {"p", "page", "resultsperpage", "s", "sd"}
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


class MissingKey(RuntimeError):
    """Raised when the API key or its email address is not in the environment."""


def credentials() -> Tuple[str, str]:
    """Return ``(key, email)`` from the environment.

    Raises:
        MissingKey: If either is unset.
    """
    key, email = os.environ.get(KEY_ENV, "").strip(), os.environ.get(EMAIL_ENV, "").strip()
    if not key or not email:
        raise MissingKey(f"Set {KEY_ENV} and {EMAIL_ENV} to read USAJOBS (see SETUP.md)")
    return key, email


def api_params(url: str) -> Dict[str, str]:
    """Return the API parameters a search-page or API *url* asks for.

    Raises:
        ValueError: If *url* is not a USAJOBS search.
    """
    host = urlsplit(url).netloc.lower()
    if not host.endswith("usajobs.gov"):
        raise ValueError(f"Not a USAJOBS search URL: {url}")
    from_site = host != HOST
    params: Dict[str, List[str]] = {}
    for key, values in query(url).items():
        if key.lower() in DROPPED:
            continue
        name = SITE_PARAMS.get(key.lower(), key) if from_site else key
        params.setdefault(name, []).extend(v for v in values if v)
    return {name: ";".join(values) for name, values in params.items() if values}


def metro_locations(tiers: Sequence[int] = (1, 2)) -> List[str]:
    """Return the centre of each ``locations.json`` metro in *tiers*, as the API names places."""
    from .. import location_filter

    names: List[str] = []
    for metro in location_filter.default_filter().metros:
        if metro.tier in tiers and metro.centers:
            state, town, _ = metro.centers[0]
            name = f"{town}, {STATE_NAMES.get(state, state)}"
            if name not in names:
                names.append(name)
    return names


def location(descriptor: dict) -> str:
    """Return a posting's duty stations, ``;``-separated, counting those past :data:`MAX_PLACES`."""
    names: List[str] = []
    for place in descriptor.get("PositionLocation") or []:
        name = " ".join(str(place.get("LocationName") or "").split())
        if name and name not in names:
            names.append(name)
    if not names:
        return " ".join(str(descriptor.get("PositionLocationDisplay") or "").split())
    shown = "; ".join(names[:MAX_PLACES])
    return shown + (f" +{len(names) - MAX_PLACES}" if len(names) > MAX_PLACES else "")


def description(descriptor: dict) -> str:
    """Return the text a posting's list entry carries: qualifications, summary, duties, education."""
    details = (descriptor.get("UserArea") or {}).get("Details") or {}
    duties = details.get("MajorDuties") or []
    parts = [descriptor.get("QualificationSummary"), details.get("JobSummary"),
             " ".join(duties) if isinstance(duties, list) else duties, details.get("Education")]
    return "\n".join(" ".join(str(p).split()) for p in parts if p)


def parse(body: dict) -> List[Posting]:
    """Return the postings of one API response."""
    postings = []
    for item in (body.get("SearchResult") or {}).get("SearchResultItems") or []:
        descriptor = item.get("MatchedObjectDescriptor") or {}
        key = item.get("MatchedObjectId") or descriptor.get("PositionID")
        title = " ".join(str(descriptor.get("PositionTitle") or "").split())
        if not key or not title:
            continue
        postings.append(Posting(f"{NAME}:{key}", title, location(descriptor),
                                str(descriptor.get("PositionURI") or ""), description(descriptor)))
    return postings


@adapter(NAME)
def fetch(url: str, arg: str = "") -> List[Posting]:
    """Return the postings a USAJOBS search selects, across all pages.

    Raises:
        MissingKey: Without the API key and email (rows are normally skipped
            before this point: see :func:`dustpan.scraping.runnable`).
    """
    key, email = credentials()
    params = api_params(url)
    if arg.strip().lower() == "metros" and "LocationName" not in params:
        params["LocationName"] = ";".join(metro_locations())
        params.setdefault("Radius", str(METRO_RADIUS))
    headers = {"Host": HOST, "User-Agent": email, "Authorization-Key": key}
    postings: List[Posting] = []
    seen = set()
    for page in range(1, MAX_PAGES + 1):
        body = get(API, params={**params, "ResultsPerPage": str(PAGE_SIZE), "Page": str(page)},
                   headers=headers).json()
        for posting in parse(body):
            if posting.id not in seen:
                seen.add(posting.id)
                postings.append(posting)
        result = body.get("SearchResult") or {}
        pages = int((result.get("UserArea") or {}).get("NumberOfPages") or 1)
        if page >= pages or not result.get("SearchResultItems"):
            break
    else:
        logger.warning("%s has more than %d pages; read only those", url, MAX_PAGES)
    return postings


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run each row of a ``Name,Link,ClassName`` file and print what it reads."""
    from ..scraping import get_board_jobs
    from ..utils import is_internship

    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python -m dustpan.adapters.usajobs ROWS.csv")
        return 2
    try:
        credentials()
    except MissingKey as error:
        print(error)
        return 1
    with open(args[0], newline="", encoding="utf-8") as f:
        rows = [row for row in csv.DictReader(f) if (row.get("Name") or "").strip()]
    empty = 0
    for row in rows:
        try:
            titles, _, places, _, _ = get_board_jobs.__wrapped__(row["Name"], row["Link"], row["ClassName"])
        except Exception as error:  # noqa: BLE001 - report every row, whatever breaks
            print(f"ERROR  {row['Name']}: {type(error).__name__}: {error}")
            empty += 1
            continue
        interns = [t.replace("⭐️ ", "") for t in titles if is_internship(t)]
        flag = "EMPTY " if not titles else "ok    "
        empty += not titles
        print(f"{flag} {row['Name']}: {len(titles)} postings, {len(interns)} student roles"
              + (f"  e.g. {interns[0]} @ {places[titles.index('⭐️ ' + interns[0])]}"[:140] if interns else ""))
    if empty:
        print(f"\n{empty} row(s) read nothing. A wrong agency code reads nothing: check the code at "
              "https://data.usajobs.gov/api/codelist/agencysubelements before adding the row.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
