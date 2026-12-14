"""Choose which new postings go in the alert email, and lay the email out.

A run's new postings (``{"companies": {name: {"jobs": [...], "link": ...}}}``)
pass four tests, in this order, and :func:`select` records why each one that
fails was left out:

1. it is an internship, co-op or student role (:func:`dustpan.utils.is_internship`);
2. it is not for a season that has already gone by ("Summer 2026" in December 2026);
3. it is in the field (:mod:`dustpan.relevance`): ``strong``, ``generic`` or
   ``adjacent``, never ``excluded``;
4. its location is in scope (:mod:`dustpan.location_filter` and ``LOCATION_POLICY``).

What passes is grouped by location tier, then company. Postings that say they
need junior or senior standing (:mod:`dustpan.standing`) are still sent, in their
own section at the bottom, unless ``hide_upperclass_only`` is set in
``config.json``.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import branding, location_filter, relevance
from .location_filter import IN_SCOPE, OUT_OF_SCOPE, REMOTE, UNKNOWN
from .standing import UNDERCLASS, UPPERCLASS, standing
from .utils import is_internship

# Why a posting was left out of an alert (the keys of Selection.counts).
NOT_INTERNSHIP = "not an internship"
PAST_SEASON = "past season"
OFF_FIELD = "outside the field"
OFF_MAP = "location out of scope"
HIDDEN_STANDING = "needs junior or senior standing (hidden)"

TIER_HEADINGS = {
    1: "Priority metros: New York, New Jersey, Boston, Washington, the Bay Area, Los Angeles",
    2: "Other large metros",
    3: "Smaller cities",
    9: "Remote or location not stated",
}
UPPERCLASS_HEADING = "Probably needs junior or senior standing"

# ── Seasons ──────────────────────────────────────────────────────────────────

_SEASON = re.compile(r"\b(summer|fall|autumn|winter|spring)\b", re.IGNORECASE)
_YEAR = re.compile(r"\b(20[2-3]\d)\b")
# The day a season's internships are no longer worth an alert: it has begun.
_SEASON_OVER = {"spring": (3, 1), "summer": (7, 1), "fall": (10, 1), "autumn": (10, 1)}


def _season_over(season: str, year: int) -> date:
    if season == "winter":  # "Winter 2027" may mean either end of that year
        return date(year + 1, 3, 1)
    month, day = _SEASON_OVER[season]
    return date(year, month, day)


def past_season(title: str, today: Optional[date] = None) -> str:
    """Return the season a *title* is for when it has already gone by ("Summer 2026"), else "".

    A title with no year is never past; one that names several seasons or
    years is past only when all of them are. A year with no season is past
    once that year is over.
    """
    today = today or date.today()
    years = [(m.start(), int(m.group(1))) for m in _YEAR.finditer(title)]
    if not years:
        return ""
    seasons = [(m.start(), m.group(1).lower()) for m in _SEASON.finditer(title)]
    if not seasons:
        latest = max(year for _, year in years)
        return str(latest) if latest < today.year else ""
    named = []
    for position, season in seasons:
        # The year a season goes with is the next one written after it, else the nearest before.
        after = [year for at, year in years if at > position]
        year = after[0] if after else years[-1][1]
        named.append((season, year))
    if all(_season_over(season, year) <= today for season, year in named):
        season, year = named[-1]
        return f"{season.title()} {year}"
    return ""


# ── Selection ────────────────────────────────────────────────────────────────

@dataclass
class Alert:
    """One posting chosen for the email, with everything its line shows."""

    company: str
    job: Dict[str, Any]
    link: str
    relevance: relevance.Verdict
    place: location_filter.Verdict
    standing: str = ""
    standing_line: str = ""

    @property
    def title(self) -> str:
        return " ".join(self.job["title"].replace("⭐️", " ").split())

    @property
    def tier(self) -> int:
        return self.place.sort_key

    @property
    def where(self) -> str:
        """The location to show: the in-scope place, with a note when the posting lists more."""
        raw = " ".join((self.job.get("location") or "").split())
        if self.place.status == IN_SCOPE:
            several = bool(re.search(r";|\||\+\s*\d|\bmore\b|\blocations\b", raw, re.IGNORECASE))
            return self.place.place + (" + other locations" if several else "")
        if self.place.status == REMOTE:
            return "Remote"
        return raw or "location not stated"


@dataclass
class Selection:
    """What :func:`select` kept and what it left out."""

    alerts: List[Alert] = field(default_factory=list)
    # (company, title, reason, detail) for every posting left out.
    dropped: List[Tuple[str, str, str, str]] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.alerts)

    @property
    def main(self) -> List[Alert]:
        return [a for a in self.alerts if a.standing != UPPERCLASS]

    @property
    def upperclass(self) -> List[Alert]:
        return [a for a in self.alerts if a.standing == UPPERCLASS]

    @property
    def companies(self) -> List[str]:
        return sorted({a.company for a in self.alerts})

    @property
    def counts(self) -> Dict[str, int]:
        """How many postings each reason left out."""
        out: Dict[str, int] = {}
        for _, _, reason, _ in self.dropped:
            out[reason] = out.get(reason, 0) + 1
        return out

    def summary(self) -> str:
        """The email's first line: "12 new postings from 7 companies, 5 in New York/NJ"."""
        n, m = len(self.alerts), len(self.companies)
        home = sum(1 for a in self.alerts if a.place.home)
        return (f"{n} new posting{'' if n == 1 else 's'} from {m} compan{'y' if m == 1 else 'ies'}, "
                f"{home} in New York/NJ")


def load_settings(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return the alert settings of ``config.json``: ``LOCATION_POLICY`` and ``hide_upperclass_only``."""
    if config is None:
        from .config import load_config

        config = load_config()
    return {"policy": location_filter.load_policy(config),
            "hide_upperclass_only": bool(config.get("hide_upperclass_only", False))}


def job_standing(job: Dict[str, Any]) -> Tuple[str, str]:
    """Return a stored posting's class standing: from its title, else what its description said."""
    label, line = standing(job.get("title", ""))
    if label:
        return label, line
    return job.get("standing", ""), job.get("standing_line", "")


def select(message: Dict[str, Any], sectors: Optional[Dict[str, str]] = None,
           settings: Optional[Dict[str, Any]] = None, today: Optional[date] = None,
           locations: Optional[location_filter.LocationFilter] = None,
           classifier: Optional[relevance.Classifier] = None) -> Selection:
    """Sort a run's new postings into those to email and those left out.

    Args:
        message: ``{"companies": {name: {"jobs": [...], "link": ...}}}``.
        sectors: ``{company: Sector}``; read from ``industries.csv`` when omitted.
        settings: :func:`load_settings` output; read from ``config.json`` when omitted.
        today: The date seasons are judged against (today when omitted).
        locations: The location filter (``locations.json`` when omitted).
        classifier: The relevance classifier (``relevance.json`` when omitted).
    """
    sectors = relevance.load_sectors() if sectors is None else sectors
    settings = load_settings() if settings is None else settings
    locations = locations or location_filter.default_filter()
    classifier = classifier or relevance.default_classifier()
    out = Selection()
    for company, entry in message.get("companies", {}).items():
        sector = sectors.get(company, "")
        for job in entry.get("jobs", []):
            title = " ".join(job["title"].replace("⭐️", " ").split())
            if not is_internship(title):
                out.dropped.append((company, title, NOT_INTERNSHIP, ""))
                continue
            season = past_season(title, today)
            if season:
                out.dropped.append((company, title, PAST_SEASON, season))
                continue
            fields = [f for f in (job.get("fields") or "").split("|") if f]
            verdict = classifier.classify(title, sector, job.get("description", ""), fields)
            if not verdict.included:
                out.dropped.append((company, title, OFF_FIELD, "; ".join(verdict.reasons)))
                continue
            place = locations.check(job.get("location"))
            if not locations.keep(place, settings["policy"]):
                out.dropped.append((company, title, OFF_MAP, f"{job.get('location', '')!r}: {place.reason}"))
                continue
            label, line = job_standing(job)
            if label == UPPERCLASS and settings["hide_upperclass_only"]:
                out.dropped.append((company, title, HIDDEN_STANDING, line))
                continue
            out.alerts.append(Alert(company, job, entry.get("link", ""), verdict, place, label, line))
    return out


# ── The email ────────────────────────────────────────────────────────────────

_FONT = "font-family: monospace;"
_BADGE = ("display:inline-block; padding:1px 6px; margin-left:4px; border-radius:8px; font-size:11px; "
          "white-space:nowrap; ")
_BADGE_STYLES = {
    "discipline": "background:#e0ecff; color:#1e3a8a;",
    "underclass": "background:#dcfce7; color:#166534;",
    "upperclass": "background:#fef3c7; color:#92400e;",
    "muted": "background:#f3f4f6; color:#4b5563;",
}


def _badge(text: str, kind: str) -> str:
    return f'<span style="{_BADGE}{_BADGE_STYLES[kind]}">{html.escape(text)}</span>'


def badges(alert: Alert, classifier: Optional[relevance.Classifier] = None) -> List[Tuple[str, str]]:
    """Return an alert's badges as ``(text, kind)``: discipline, class standing, and how sure the match is."""
    classifier = classifier or relevance.default_classifier()
    out: List[Tuple[str, str]] = []
    if alert.relevance.label == relevance.GENERIC:
        out.append(("discipline not stated", "muted"))
    elif alert.relevance.label == relevance.ADJACENT:
        out.append(("adjacent", "muted"))
    elif alert.relevance.discipline:
        out.append((classifier.label_of(alert.relevance.discipline), "discipline"))
    if alert.standing == UNDERCLASS:
        out.append(("Open to underclassmen", "underclass"))
    elif alert.standing == UPPERCLASS:
        out.append(("Needs junior/senior", "upperclass"))
    return out


def _load_icons(path: str = "icons.json") -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _posting_line(alert: Alert, show_tier: bool = False) -> str:
    title = html.escape(alert.title)
    if alert.job.get("url"):
        title = f'<a href="{html.escape(alert.job["url"])}" target="_blank" style="color: inherit;">{title}</a>'
    where = f" <span style='color: #6b7280;'>· {html.escape(alert.where)}</span>"
    marks = "".join(_badge(text, kind) for text, kind in badges(alert))
    if show_tier and alert.place.status == IN_SCOPE:
        marks += _badge(f"tier {alert.place.tier}", "muted")
    why = ""
    if alert.standing_line and alert.standing_line != alert.title:
        why = (f"<div style='color:#6b7280; font-size:12px; margin:2px 0 0 0;'>“{html.escape(alert.standing_line)}”"
               "</div>")
    return f"<li style='margin-bottom: 6px; {_FONT}'>{title}{where}{marks}{why}</li>"


def _company_blocks(alerts: Iterable[Alert], icons: Dict[str, Any], show_tier: bool = False) -> List[str]:
    """Return the HTML for *alerts* grouped by company: New York/NJ employers first, then by name."""
    by_company: Dict[str, List[Alert]] = {}
    for alert in alerts:
        by_company.setdefault(alert.company, []).append(alert)
    order = sorted(by_company, key=lambda c: (not any(a.place.home for a in by_company[c]), c.casefold()))
    lines: List[str] = []
    for company in order:
        group = sorted(by_company[company], key=lambda a: (a.tier, not a.place.home, a.title.casefold()))
        icon = icons.get(company, "")
        if not isinstance(icon, str):
            icon = icon.get("email", "")
        icon_html = (f'<img src="{html.escape(icon)}" alt="" height="20" '
                     f'style="vertical-align:middle; margin-right:6px;">' if icon else "")
        lines.append('<div style="margin-bottom: 22px;">')
        lines.append(f'<h3 style="margin-bottom: 4px; {_FONT}">{icon_html}{html.escape(company)}</h3>')
        lines.append("<ul style='margin-top: 4px;'>")
        lines.extend(_posting_line(alert, show_tier) for alert in group)
        lines.append("</ul>")
        link = group[0].link
        if link:
            lines.append(f'<p style="margin-top: 4px;"><strong>🔗 <a style="{_FONT}" href="{html.escape(link)}" '
                         f'target="_blank">Apply Here</a></strong></p>')
        lines.append("</div>")
    return lines


def render(selection: Selection, heading: str = branding.INTERNSHIP_HEADING,
           icons: Optional[Dict[str, Any]] = None) -> str:
    """Return the alert email's HTML body for a *selection*."""
    icons = _load_icons() if icons is None else icons
    lines = [f'<h1 style="{_FONT}">{heading}</h1>',
             f'<p style="{_FONT} font-size: 14px;"><strong>{html.escape(selection.summary())}</strong></p>']
    main = selection.main
    for tier in (1, 2, 3, 9):
        group = [a for a in main if a.tier == tier]
        if not group:
            continue
        lines.append('<hr style="margin-top: 24px; margin-bottom: 16px;">')
        lines.append(f'<h2 style="{_FONT} font-size: 16px;">{html.escape(TIER_HEADINGS[tier])} '
                     f'<span style="color:#6b7280; font-weight:normal;">({len(group)})</span></h2>')
        lines.extend(_company_blocks(group, icons))
    upper = selection.upperclass
    if upper:
        lines.append('<hr style="margin-top: 24px; margin-bottom: 16px;">')
        lines.append(f'<h2 style="{_FONT} font-size: 16px; color:#92400e;">{html.escape(UPPERCLASS_HEADING)} '
                     f'<span style="color:#6b7280; font-weight:normal;">({len(upper)})</span></h2>')
        lines.append(f'<p style="{_FONT} font-size: 12px; color:#6b7280;">These say they want rising juniors or '
                     "seniors. Worth a look for next year, or an email to the recruiter.</p>")
        lines.extend(_company_blocks(upper, icons, show_tier=True))
    lines.append('<hr style="margin-top: 20px; margin-bottom: 20px;">')
    lines.append(branding.footer_html())
    return "\n".join(lines)


def format_message(message: Dict[str, Any]) -> str:
    """Return the alert email's HTML body for a run's new postings."""
    return render(select(message))


# ── The dry run's report ─────────────────────────────────────────────────────

def scrape_report(data: Dict[str, Any], companies: Iterable[Any], sectors: Optional[Dict[str, str]] = None,
                  settings: Optional[Dict[str, Any]] = None, today: Optional[date] = None) -> str:
    """Return a Markdown report of what each company's board holds and what the filters keep.

    *data* is storage contents after a scrape and *companies* the rows scraped.
    For each company: the open postings read (after the row's own ``FILTER``),
    how many are internships, how many of those survive each filter, and the
    scrape's error if it failed. Companies with an error or no internship that
    survives come first, since those are the rows to look at.
    """
    sectors = relevance.load_sectors() if sectors is None else sectors
    settings = load_settings() if settings is None else settings
    failing = data.get("failing", {})
    rows = []
    totals = {"read": 0, "interns": 0, "kept": 0}
    for company in companies:
        jobs = [j for j in data.get("companies", {}).get(company.name, []) if isinstance(j, dict) and "closed" not in j]
        picked = select({"companies": {company.name: {"jobs": jobs, "link": company.link}}}, sectors, settings, today)
        counts = picked.counts
        interns = len(jobs) - counts.get(NOT_INTERNSHIP, 0)
        error = failing.get(company.name, {})
        error = error.get("error", "") if isinstance(error, dict) else str(error or "")
        examples = "; ".join(a.title for a in picked.alerts[:2])
        rows.append((company.name, sectors.get(company.name, ""), len(jobs), interns, counts.get(PAST_SEASON, 0),
                     counts.get(OFF_FIELD, 0), counts.get(OFF_MAP, 0), len(picked.alerts), len(picked.upperclass),
                     error, examples))
        totals["read"] += len(jobs)
        totals["interns"] += interns
        totals["kept"] += len(picked.alerts)
    rows.sort(key=lambda r: (not r[9], r[7] > 0, r[3] > 0, r[0].casefold()))
    errors = sum(1 for r in rows if r[9])
    empty = sum(1 for r in rows if not r[9] and not r[2])
    lines = [
        "# Scrape report",
        "",
        f"{len(rows)} companies scraped: {totals['read']} open postings read, {totals['interns']} of them internships, "
        f"{totals['kept']} that an alert would show. {errors} companies failed and {empty} returned nothing.",
        "",
        "Columns: postings read (after the row's own FILTER), internships among them, then how many internships "
        "each filter removed (past season, outside the field, location out of scope), how many remain, and how many "
        "of those say they need junior or senior standing.",
        "",
        "| Company | Sector | Read | Internships | Past season | Off field | Off map | Kept | Upperclass-only | Error | Examples kept |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in rows:
        cells = [str(c).replace("|", "/").replace("\n", " ") for c in r]
        cells[9] = cells[9][:120]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


DECISION_COLUMNS = ("Company", "Title", "Location", "Decision", "Relevance", "Discipline", "Tier", "Metro", "Standing", "Why")


def decisions(data: Dict[str, Any], companies: Iterable[Any], sectors: Optional[Dict[str, str]] = None,
              settings: Optional[Dict[str, Any]] = None, today: Optional[date] = None) -> List[Tuple[str, ...]]:
    """Return one row per open internship saying what the filters decided and why.

    The rows follow :data:`DECISION_COLUMNS`; a dry run writes them as a CSV so
    a wrong decision can be traced to the rule that made it. Postings that are
    not internships are left out.
    """
    sectors = relevance.load_sectors() if sectors is None else sectors
    settings = load_settings() if settings is None else settings
    rows: List[Tuple[str, ...]] = []
    for company in companies:
        jobs = [j for j in data.get("companies", {}).get(company.name, []) if isinstance(j, dict) and "closed" not in j]
        picked = select({"companies": {company.name: {"jobs": jobs, "link": company.link}}}, sectors, settings, today)
        # Several postings can share a title, so each title keeps its places in order
        # and a kept posting takes its own place out of the queue.
        places: Dict[str, List[str]] = {}
        for job in jobs:
            places.setdefault(" ".join(job["title"].replace("⭐️", " ").split()), []).append(job.get("location") or "")
        for alert in picked.alerts:
            waiting = places.get(alert.title, [])
            if (alert.job.get("location") or "") in waiting:
                waiting.remove(alert.job.get("location") or "")
            shown = "upperclass section" if alert in picked.upperclass else "kept"
            rows.append((company.name, alert.title, alert.job.get("location") or "", shown, alert.relevance.label,
                         alert.relevance.discipline or "", str(alert.place.tier or ""), alert.place.metro or "",
                         alert.standing, "; ".join(alert.relevance.reasons)))
        for name, title, reason, why in picked.dropped:
            if reason != NOT_INTERNSHIP:
                waiting = places.get(title, [])
                rows.append((name, title, waiting.pop(0) if waiting else "", f"dropped: {reason}", "", "", "", "", "", why))
    return rows
