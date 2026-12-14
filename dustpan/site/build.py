"""Build the site: one HTML page with its data inside.

The page lists the internships the bot is tracking at the companies it
scrapes, open or closed in the last :data:`RECENT_DAYS`, with when each
company is expected to open for the coming summer (:mod:`dustpan.site.forecast`).
It is static, so GitHub Pages can serve it; the bot rebuilds it after each run.

Internships are the titles the bot itself starred (``⭐️``) that an alert email
would also show (:func:`alert_fields`): in the field (:mod:`dustpan.relevance`),
somewhere ``locations.json`` covers (:mod:`dustpan.location_filter`) and not for
a season already gone by. Each carries the email's badges: discipline, metro
and location tier, and class standing. Season, degree and field come from the
analytics title parser.

The new-grad view lists unstarred titles that name a civil, environmental or
construction engineering role (:func:`dustpan.analytics.titles.is_engineering_role`)
and either say new grad or early career in the title, or carry the description
line the scraper found saying the role takes new grads (``early``, see
:mod:`dustpan.early_career`). They never go in an email: only starred titles do.

``template.html`` is written as a page body (title, styles, markup, scripts,
no ``<html>`` or ``<head>``) so the same file can also be previewed as a
claude.ai artifact; :func:`render` wraps it in a document for the site. It
names the project and links its repository only through the markers of
:func:`dustpan.analytics.dataset.brand_markers`.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pytz

from dustpan import location_filter, relevance
from dustpan.alerts import job_standing, past_season
from dustpan.analytics.dataset import fill_branding, load_industries
from dustpan.analytics.sources import STORAGE
from dustpan.analytics.titles import is_engineering_role, is_senior_title, parse_title
from dustpan.health import find_issues, status
from dustpan.lists import REPO_ROOT, listed_companies, scraped_companies
from dustpan.models import Company
from dustpan.scraping import CHECKED_KEY, NA_DATE
from dustpan.utils import board_link

from . import geo, logos
from .places import STATES, Gazetteer, parse
from .forecast import Forecast, SeasonRow, forecast, openings, season_rows

logger = logging.getLogger(__name__)

TEMPLATE = Path(__file__).with_name("template.html")
DATA_MARKER = "__DATA__"
STAR = "⭐️"
# Closed internships stay on the site this long, for the "recently closed" view.
RECENT_DAYS = 30
EASTERN = pytz.timezone("US/Eastern")
# What the alert email would say about an internship (see alert_fields); blank
# on every other row. ``tier`` here is the location's (1 to 3, 0 when it is
# remote or not stated), not the company's size tier.
NO_ALERT_FIELDS: Dict[str, Any] = {"discipline": "", "relevance": "", "tier": 0, "metro": "", "standing": ""}
# The day the scrapes were widened to read new-grad roles too. Roles already open
# at those companies were recorded undated, so an undated new-grad role was open by
# this day (or by the season's start, if that is later).
NEW_GRAD_SINCE = date(2026, 11, 6)
# A past season with fewer dated internships than this is too thin to show
# (Summer 2025: tracking began in June 2025, so it is nearly all backlog).
PAST_MIN_DATED = 200
# The All jobs tab's other postings (~12k, about as big as the rest of the
# page) sit in this file beside the page, fetched only when the tab opens.
JOBS_FILE = "jobs.json"
# Their fields: no map, season or degree, which full-time roles don't have.
OTHER_FIELDS = ["company", "title", "url", "location", "found", "closed", "field"]

# The document around template.html for the site; artifact previews get the
# same reset from claude.ai.
DOCUMENT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
:root {{ padding-top: env(safe-area-inset-top, 0px); padding-bottom: env(safe-area-inset-bottom, 0px); }}
body {{ margin: 0; }}
img {{ max-width: 100%; }}
[hidden] {{ display: none !important; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def _closed_recently(closed: str, today: date) -> bool:
    try:
        return date.fromisoformat(closed) >= today - timedelta(days=RECENT_DAYS)
    except ValueError:  # "N/A": closed before tracking began
        return False


def _listed(entry: Any, today: date) -> bool:
    """Return True for a stored posting that is open or closed in the last :data:`RECENT_DAYS`."""
    if not isinstance(entry, dict) or not entry.get("title"):
        return False
    closed = entry.get("closed", "")
    return not closed or _closed_recently(closed, today)


def _row(name: str, entry: Dict[str, Any], title: str) -> Dict[str, Any]:
    """Return a posting as the site's row: its title plus the fields the page filters on."""
    parsed = parse_title(title)
    found = entry.get("date", NA_DATE)
    return {
        "company": name,
        "title": title,
        "url": entry.get("url", ""),
        "location": entry.get("location", ""),
        "found": "" if found == NA_DATE else found,
        "closed": entry.get("closed", ""),
        "season": parsed.season or "",
        "year": parsed.target_year or 0,
        "degree": parsed.degree or "",
        "field": parsed.domain,
        "early": "",
        **NO_ALERT_FIELDS,
    }


def discipline_label(verdict: relevance.Verdict) -> str:
    """Return an internship's discipline badge, worded as :func:`dustpan.alerts.badges` words it."""
    if verdict.label == relevance.GENERIC:
        return "discipline not stated"
    if verdict.label == relevance.ADJACENT:
        return "adjacent"
    return relevance.default_classifier().label_of(verdict.discipline) if verdict.discipline else ""


def alert_fields(entry: Dict[str, Any], title: str, sector: str, today: date) -> Optional[Dict[str, Any]]:
    """Return what an alert email would show for a stored internship, or None if it would leave it out.

    Left out, as by :func:`dustpan.alerts.select`: a season already gone by, a
    title outside the field, and a place no metro in ``locations.json`` covers.
    The email's ``LOCATION_POLICY`` and ``hide_upperclass_only`` settings are not
    applied here: the page shows the tier and standing and lets the reader filter.

    Args:
        entry: The stored posting.
        title: Its title without the star.
        sector: Its company's ``Sector`` in ``industries.csv`` ("" if untagged).
        today: The day seasons are judged against.
    """
    if past_season(title, today):
        return None
    described = [f for f in (entry.get("fields") or "").split("|") if f]
    verdict = relevance.classify(title, sector, fields=described)
    if not verdict.included:
        return None
    place = location_filter.check(entry.get("location"))
    if place.status == location_filter.OUT_OF_SCOPE:
        return None
    return {
        "discipline": discipline_label(verdict),
        "relevance": verdict.label,
        "tier": place.tier or 0,
        "metro": place.metro,
        "standing": job_standing(entry)[0],
    }


def internship_rows(name: str, entries: Iterable[Any], today: date, sector: str = "") -> List[Dict[str, Any]]:
    """Return the site's rows for one company's stored internships.

    Open ones and those closed in the last :data:`RECENT_DAYS` that an alert
    would show (:func:`alert_fields`); titles lose their star and gain the
    fields the page filters on. *sector* is the company's in ``industries.csv``.
    """
    rows = []
    for entry in entries:
        if not _listed(entry, today) or not entry["title"].startswith(STAR):
            continue
        title = entry["title"][len(STAR):].strip()
        shown = alert_fields(entry, title, sector, today)
        if shown is not None:
            rows.append({**_row(name, entry, title), **shown})
    return rows


def new_grad_rows(name: str, entries: Iterable[Any], today: date) -> List[Dict[str, Any]]:
    """Return the site's rows for one company's new-grad engineering roles.

    Unstarred titles, open or closed lately like internships, that name a
    civil, environmental or construction engineering role and either read as
    new grad, or (below senior level) carry a description line saying the role
    takes new grads, which the row keeps as ``early`` to show why it is listed.
    """
    rows = []
    for entry in entries:
        if not _listed(entry, today) or entry["title"].startswith(STAR):
            continue
        title = entry["title"].strip()
        if not is_engineering_role(title):
            continue
        if parse_title(title).level == "new_grad":
            rows.append(_row(name, entry, title))
        elif entry.get("early") and not is_senior_title(title):
            rows.append({**_row(name, entry, title), "early": entry["early"]})
    return rows


def other_rows(name: str, entries: Iterable[Any], today: date, sector: str = "") -> List[Dict[str, Any]]:
    """Return the site's rows for one company's other stored postings.

    Everything open or closed lately that is neither on the internship view
    (:func:`internship_rows`) nor a new-grad role (:func:`new_grad_rows`), so
    the All jobs tab, which adds those two lists, shows each posting once. An
    internship the internship view leaves out (an accounting intern, a season
    gone by) is still a posting, and is listed here without its star.
    """
    rows = []
    for entry in entries:
        if not _listed(entry, today):
            continue
        if entry["title"].startswith(STAR):
            if not internship_rows(name, [entry], today, sector):
                rows.append(_row(name, entry, entry["title"][len(STAR):].strip()))
        elif not new_grad_rows(name, [entry], today):
            rows.append(_row(name, entry, entry["title"].strip()))
    return rows


def season_window(cycle: int) -> tuple[date, date]:
    """Return the days a season's timeline spans: June before last through June.

    July starts most hiring for the next summer; the June before it holds the
    early birds and whatever was already open when tracking began.
    """
    return date(cycle - 1, 6, 1), date(cycle, 6, 30)


def past_seasons(rows: Iterable[SeasonRow], index: Dict[str, int], current_cycle: int) -> List[Dict[str, Any]]:
    """Return each finished season's internships for the site's past seasons view, newest first.

    Only companies in *index* (name → position in the payload's companies)
    count. A title appears once per company and season, at its first sighting.
    Postings are columns like the live ones; ``day`` counts from the season's start.
    """
    by_cycle: Dict[int, Dict[tuple, SeasonRow]] = defaultdict(dict)
    for row in sorted(rows, key=lambda r: r.day):
        start, end = season_window(row.cycle)
        if row.company in index and row.cycle < current_cycle and start <= row.day <= end:
            by_cycle[row.cycle].setdefault((row.company, row.title), row)
    fields = ["company", "title", "day", "backlog", "season", "year", "degree", "field"]
    seasons = []
    for cycle in sorted(by_cycle, reverse=True):
        found = list(by_cycle[cycle].values())
        if sum(not r.backlog for r in found) < PAST_MIN_DATED:
            continue
        start, end = season_window(cycle)
        seasons.append({
            "cycle": cycle,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "fields": fields,
            "rows": [[index[r.company], r.title, (r.day - start).days, int(r.backlog), r.season,
                      r.target_year, r.degree, r.domain] for r in found],
        })
    return seasons


class Mapper:
    """Turns location text into the site's map references, numbering towns as they appear.

    A posting's ``where`` is a list of: town indexes into :attr:`towns`
    (``[name, state, x, y]``), bare state codes where no town is known, and
    ``"remote"``, ``"abroad"`` or ``"vague"``; it is empty when the board gave no
    location at all.
    """

    def __init__(self, gazetteer: Gazetteer):
        self.gazetteer = gazetteer
        self.towns: List[list] = []
        self._index: Dict[tuple, int] = {}
        self._cache: Dict[str, list] = {}

    def where(self, location: str) -> list:
        if location in self._cache:
            return self._cache[location]
        found = parse(location, self.gazetteer)
        refs: list = []
        for state, town in found.places:
            point = self.gazetteer.point(state, town) if town else None
            if point is None:
                refs.append(state)
                continue
            key = (state, town.casefold())
            if key not in self._index:
                self._index[key] = len(self.towns)
                self.towns.append([town, state, *point])
            refs.append(self._index[key])
        refs += [flag for flag in ("remote", "abroad", "vague") if getattr(found, flag)]
        if location and not refs:
            refs.append("vague")
        self._cache[location] = list(dict.fromkeys(refs))
        return self._cache[location]


def build_payload(
    storage: Dict[str, Any],
    companies: List[Company],
    forecasts: Dict[str, Forecast],
    industries: Dict[str, Dict[str, str]],
    icons: Dict[str, str],
    now: datetime,
    history: Iterable[SeasonRow] = (),
    gazetteer: Optional[Gazetteer] = None,
    state_paths: Optional[Dict[str, str]] = None,
    listed: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Assemble everything the page shows.

    Args:
        storage: ``storage.json`` contents.
        companies: The active list's companies, in list order.
        forecasts: Each company's opening forecast, by name.
        industries: ``industries.csv`` tagging (sector, tier, segment), by name.
        icons: Each company's logo, as a URL or ``data:`` URI, by name.
        now: The build time.
        history: Past internships (:func:`dustpan.site.forecast.season_rows`)
            for the past seasons view.
        gazetteer: Town lookup for placing postings on the map; without it
            (or *state_paths*) the page has no map.
        state_paths: Each state's outline, from :func:`dustpan.site.geo.load_states`.
        listed: The ``COMPANY_LIST`` companies' names: the page's Alert list
            tab shows these and no others. Without a list every company is on
            it, as every company is in the emails.
    """
    today = now.date()
    listed = set(listed) if listed is not None else None
    stored = storage.get("companies", {})
    checked = storage.get(CHECKED_KEY, {})
    issues = {i.company: i for i in find_issues(storage, [c.name for c in companies], today)}
    company_rows, postings, new_grad = [], [], []
    for company in companies:
        tags = industries.get(company.name, {})
        fc = forecasts.get(company.name)
        company_rows.append({
            "name": company.name,
            # What kind of employer it is (civil design, construction, public
            # agency…), which the sector picker groups by; "unknown" and a
            # blank tier for a company industries.csv doesn't tag.
            "sector": tags.get("sector") or "unknown",
            "tier": tags.get("tier", ""),
            "segment": tags.get("segment", ""),
            # On the Alert list tab: the alert list's companies, the same ones
            # the usual emails cover.
            "listed": company.name in listed if listed is not None else True,
            "careers": board_link(company.link),
            "icon": icons.get(company.name, ""),
            "checked": checked.get(company.name, ""),
            "health": status(issues.get(company.name)),
            "forecast": fc.as_dict() if fc else None,
        })
        postings += internship_rows(company.name, stored.get(company.name, []), today, tags.get("sector", ""))
        new_grad += new_grad_rows(company.name, stored.get(company.name, []), today)

    index = {c["name"]: i for i, c in enumerate(company_rows)}
    mapper = Mapper(gazetteer) if gazetteer and state_paths else None
    for p in postings + new_grad:
        p["where"] = mapper.where(p["location"]) if mapper else []
    fields = ["company", "title", "url", "location", "found", "closed", "season", "year", "degree", "field", "where",
              "early", *NO_ALERT_FIELDS]

    # Columns rather than one object per posting: the page embeds this.
    def columns(rows: List[Dict[str, Any]]) -> List[list]:
        return [[index[p["company"]] if f == "company" else p[f] for f in fields] for p in rows]

    cycle = next(iter(forecasts.values())).cycle if forecasts else today.year + 1
    return {
        "generated": now.isoformat(timespec="minutes"),
        "today": today.isoformat(),
        "cycle": cycle,
        "recentDays": RECENT_DAYS,
        # Undated postings were already open on the season's first scrape.
        "seasonStart": STORAGE.epoch_start.isoformat(),
        "companies": company_rows,
        "fields": fields,
        "postings": columns(postings),
        # Same fields as postings.
        "newGrad": {
            "since": max(STORAGE.epoch_start, NEW_GRAD_SINCE).isoformat(),
            "postings": columns(new_grad),
        },
        # The All jobs tab's other postings (see other_jobs), fetched when it
        # opens; the build time in the URL keeps a cached copy from pairing
        # with a newer page, whose company numbers may differ.
        "allJobs": {"src": f"{JOBS_FILE}?v={now:%Y%m%d%H%M}"},
        "past": past_seasons(history, index, cycle),
        "map": {"width": geo.WIDTH, "height": geo.HEIGHT, "states": state_paths, "names": STATES,
                "towns": mapper.towns} if mapper else None,
    }


def other_jobs(storage: Dict[str, Any], companies: List[Company], today: date,
               industries: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, Any]:
    """Return :data:`JOBS_FILE`'s contents: every company's :func:`other_rows`.

    Companies are numbered by their place in *companies*, as on the page;
    *industries* is the same tagging :func:`build_payload` is given.
    """
    stored = storage.get("companies", {})
    industries = industries or {}
    postings = []
    for i, company in enumerate(companies):
        sector = industries.get(company.name, {}).get("sector", "")
        for r in other_rows(company.name, stored.get(company.name, []), today, sector):
            postings.append([i if f == "company" else r[f] for f in OTHER_FIELDS])
    return {"fields": OTHER_FIELDS, "postings": postings}


def _json(value: Any) -> str:
    # NaN (pandas' missing value) isn't JSON: the page would fail to load.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def render(payload: Dict[str, Any], template: str, document: bool = True) -> str:
    """Return the page with *payload* and the project's name and links inside.

    The page is a full document, or a bare body for an artifact preview.

    Raises:
        ValueError: If the template has no :data:`DATA_MARKER`.
    """
    if DATA_MARKER not in template:
        raise ValueError(f"template has no {DATA_MARKER} marker")
    # A literal "</script>" in a title would close the data block early.
    data = _json(payload).replace("</", "<\\/")
    # Branding first, so a job title can never be read as one of its markers.
    body = fill_branding(template).replace(DATA_MARKER, data)
    return DOCUMENT.format(body=body) if document else body


def load_history(names: List[str], today: date) -> tuple[Dict[str, Forecast], List[SeasonRow]]:
    """Return *names*' forecasts and every past internship, from the full scrape history.

    Forecasts follow summer internships only; the past seasons view shows
    every season's. A deployment that has scraped nothing yet has neither.
    """
    from dustpan.analytics import build_dataset

    df = build_dataset(today=today)
    if df.empty:
        return {}, []
    forecasts = {f.company: f for f in forecast(names, openings(df), today)}
    return forecasts, season_rows(df, summer_only=False, keep_uncertain=True)


def build_site(out_dir: Path, now: Optional[datetime] = None, document: bool = True,
               storage_path: Path = REPO_ROOT / "storage.json") -> Path:
    """Write ``index.html`` for every company the bot scrapes into *out_dir* and return its path.

    That's every company while anyone is on ``all_internships_bcc``; the page's
    Alert list tab narrows it to the ``COMPANY_LIST`` companies.
    """
    now = now or datetime.now(EASTERN)
    storage = json.loads(storage_path.read_text(encoding="utf-8"))
    companies = scraped_companies()
    listed = listed_companies()
    icons = {c.name: logos.data_uri(c.name) for c in companies}
    forecasts, history = load_history([c.name for c in companies], now.date())
    industries = load_industries()
    payload = build_payload(storage, companies, forecasts, industries, icons, now, history,
                            Gazetteer(geo.load_places()), geo.load_states(),
                            listed=[c.name for c in listed] if listed is not None else None)
    jobs = other_jobs(storage, companies, now.date(), industries)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / JOBS_FILE).write_text(_json(jobs), encoding="utf-8")
    path = out_dir / "index.html"
    path.write_text(render(payload, TEMPLATE.read_text(encoding="utf-8"), document), encoding="utf-8")
    logger.info("wrote %s: %d companies, %d internships, %d new-grad roles, %d other jobs", path,
                len(payload["companies"]), len(payload["postings"]), len(payload["newGrad"]["postings"]),
                len(jobs["postings"]))
    return path
