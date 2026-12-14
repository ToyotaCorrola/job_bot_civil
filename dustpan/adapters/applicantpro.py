"""Read ApplicantPro (isolved Talent Acquisition) career sites.

A row's Link is the company's career site, ``https://<company>.applicantpro.com/jobs/``
(some sites are on ``applicantpool.com``, the same system).
Its page fills the list from ``/core/jobs/<site id>?getParams={}``, plain JSON
holding every open job; the site id is the largest ``domain_id`` in the page's
source (the other is the vendor's own). One request reads the whole board.

Each job's ``id`` is the stable key and ``jobUrl`` its page; ``city`` and
``abbreviation`` (the state) make the location.
"""
from __future__ import annotations

import re
from typing import List
from urllib.parse import urlsplit

from ..models import Posting
from .base import adapter, format_place, get

NAME = "applicantpro"
_HOST = re.compile(r"^[\w-]+\.applicant(?:pro|pool)\.com$", re.IGNORECASE)
_SITE_ID = re.compile(r'domain_?id"?\s*[:=]\s*"?(\d+)', re.IGNORECASE)


def site_root(url: str) -> str:
    """Return the career site's root, ``https://<company>.applicantpro.com``.

    Raises:
        ValueError: If *url* is not an ApplicantPro career site.
    """
    host = urlsplit(url).netloc.lower()
    if not _HOST.match(host) or host.startswith("www."):
        raise ValueError(f"Not an ApplicantPro career site URL: {url}")
    return f"https://{host}"


def site_id(html: str) -> str:
    """Return the career site's id from its page source.

    Raises:
        ValueError: If the page names none.
    """
    ids = [int(found) for found in _SITE_ID.findall(html)]
    if not ids:
        raise ValueError("ApplicantPro page names no domain_id")
    # The vendor's own root domain has a small id; the company's site is the other.
    return str(max(ids))


def location(job: dict) -> str:
    """Return a job's "City, ST", or its ``jobLocation`` text when it gives no city."""
    place = format_place(job.get("city"), job.get("abbreviation") or job.get("stateName"),
                         "United States" if (job.get("iso3") or "USA") == "USA" else job.get("iso3"))
    return place if job.get("city") else " ".join(str(job.get("jobLocation") or place).split())


@adapter(NAME)
def fetch(url: str, arg: str = "") -> List[Posting]:
    """Return every open job on an ApplicantPro career site."""
    root = site_root(url)
    body = get(f"{root}/core/jobs/{site_id(get(root + '/jobs/').text)}", params={"getParams": "{}"}).json()
    return [
        Posting(f"{NAME}:{job['id']}", " ".join(str(job["title"]).split()), location(job),
                str(job.get("jobUrl") or f"{root}/jobs/{job['id']}"))
        for job in (body.get("data") or {}).get("jobs") or [] if job.get("id") and job.get("title")
    ]
