"""Every name, heading, subject line and link this deployment shows a person.

Change the wording here and the alert email, the README, the site and the
mail clean-up all follow. :data:`INTERNSHIP_SUBJECT` in particular is read both
by ``main.py`` (to send) and by :mod:`dustpan.mail_cleanup` (to find old alerts),
so the two can't drift apart.

The repository and site links are worked out from ``GITHUB_REPOSITORY``
("owner/repo"), which GitHub Actions sets on every run, so nothing needs
editing after the repository is created. Outside Actions they fall back to
placeholders; set ``DUSTPAN_REPO`` ("owner/repo") to preview real links locally.
"""
from __future__ import annotations

import os

PROJECT_NAME = "dustpan-civil"
DISPLAY_NAME = "Dustpan Civil"
TAGLINE = (
    "Internships, co-ops and student roles in civil, environmental, water, structural, "
    "geotechnical, transportation and construction engineering, read from employers' own job boards."
)
# What the tracked companies are, for sentences like "… of {FIELD} companies".
FIELD = "civil engineering and construction"

# ── Email ─────────────────────────────────────────────────────────────────────
INTERNSHIP_SUBJECT = "🏗️ New Civil & Environmental Internships"
INTERNSHIP_HEADING = "New Civil & Environmental Internships"
FULLTIME_SUBJECT = "💼 New Full-Time Civil & Environmental Roles"
FULLTIME_HEADING = "New Full-Time Civil & Environmental Roles"
# The words Gmail's search is given to prefilter old alerts (no emoji, no "&").
INTERNSHIP_SUBJECT_SEARCH = "New Civil Environmental Internships"
HEALTH_SUBJECT_PREFIX = f"{PROJECT_NAME} health"
# The domain in each alert's Message-ID (threads a day's alerts together).
MESSAGE_ID_DOMAIN = PROJECT_NAME

# ── Links ─────────────────────────────────────────────────────────────────────
PLACEHOLDER_REPO = f"REPLACE_ME/{PROJECT_NAME}"


def repo_slug() -> str:
    """Return "owner/repo" for this deployment (a placeholder outside GitHub Actions)."""
    return (os.environ.get("DUSTPAN_REPO") or os.environ.get("GITHUB_REPOSITORY") or PLACEHOLDER_REPO).strip()


def repo_url() -> str:
    """Return the repository's page on GitHub."""
    return f"https://github.com/{repo_slug()}"


def site_url() -> str:
    """Return where GitHub Pages serves ``python -m dustpan.site``."""
    owner, _, repo = repo_slug().partition("/")
    return f"https://{owner.lower()}.github.io/{repo}/"


def footer_html() -> str:
    """Return the line that closes every alert email."""
    url = repo_url()
    shown = url.removeprefix("https://")
    return (
        '<p style="font-family: monospace;">🏗️ View all companies at '
        f'<a href="{url}" target="_blank">{shown}</a></p>'
    )
