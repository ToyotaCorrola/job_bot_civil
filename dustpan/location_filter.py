"""Decide whether a posting's location is somewhere alerts should cover.

A posting's free-text location ("Hauppauge, NY", "Empire State Building, New
York, New York", "US-CA-Irvine", "2 Locations", "Remote") is read with
:mod:`dustpan.site.places` and compared with the metros in ``locations.json``.
The result is one of four statuses:

* ``in_scope`` with a tier (1, 2 or 3) and the metro that accepted it;
* ``out_of_scope``: a named place no metro accepts (a rural town, a city
  abroad, a state with no accepted metro);
* ``remote``;
* ``unknown``: nothing placeable ("Multiple Locations", a bare state, no text).

A metro accepts a town that is in its ``towns`` list, that lies within the
radius of one of its ``centers`` (measured on the Census place data the site
map already uses, so suburbs need no list), or whose state is in ``states``.
A posting with several locations is in scope if any one is, and the best-tier
one is the place shown.

``LOCATION_POLICY`` in ``config.json`` says what an alert keeps: which tiers,
and whether remote and unknown locations are kept (both are labelled).

Check any text from the command line::

    python -m dustpan.location_filter "Hauppauge, NY"
"""
from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .site import places
from .site.places import Gazetteer

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCATIONS_PATH = REPO_ROOT / "locations.json"

IN_SCOPE = "in_scope"
OUT_OF_SCOPE = "out_of_scope"
REMOTE = "remote"
UNKNOWN = "unknown"

# The Census places are stored as points on the site's map (d3 geoAlbersUsa at
# scale 1300): one unit there is 1/1300 of the Earth's radius.
MILES_PER_UNIT = 3958.8 / 1300

DEFAULT_POLICY: Dict[str, Any] = {
    "tiers": [1, 2, 3],
    "allow_remote": True,
    "allow_unknown": True,
    "drop_out_of_scope": True,
}

# "US-NY-New York", "USA - CA - Irvine": country, state, town joined by dashes.
_DASHED_US = re.compile(r"^(?:US|USA|United States)\s*[-–]\s*([A-Za-z]{2})\s*[-–]\s*(.+)$", re.IGNORECASE)
# "NY - New York", "CA-Irvine": state first.
_STATE_FIRST = re.compile(r"^([A-Z]{2})\s*[-–:]\s*(.+)$")
# "New York NY", "Boston MA 02110": a town, then its state with no comma.
_NO_COMMA = re.compile(r"^(.+?)\s+([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?$")
# "City, ST" anywhere in a longer text ("Field Office - Newark, NJ (Hybrid)").
_CITY_STATE = re.compile(r"([A-Z][A-Za-z.' -]{1,40}?),\s*([A-Z]{2})\b")
_VAGUE_WORDS = re.compile(
    r"\b(?:multiple|various|several|nationwide|locations?|flexible|tbd|to be determined|any office|all offices)\b",
    re.IGNORECASE)


@dataclass(frozen=True)
class Verdict:
    """What a location text amounts to for alerts.

    Attributes:
        status: ``in_scope``, ``out_of_scope``, ``remote`` or ``unknown``.
        tier: 1, 2 or 3 when in scope, else None.
        metro: The accepting metro's name when in scope, else "".
        place: The in-scope place as "Town, ST" (the one to show), else "".
        reason: A short account of why, for the CLI and the spot checks.
        home: Whether the metro is marked ``home`` (New York and New Jersey).
    """

    status: str
    tier: Optional[int] = None
    metro: str = ""
    place: str = ""
    reason: str = ""
    home: bool = False

    @property
    def sort_key(self) -> int:
        """Order for the email: tier 1, 2, 3, then remote and unknown."""
        return self.tier if self.tier else 9


@dataclass(frozen=True)
class Metro:
    name: str
    tier: int
    home: bool
    towns: frozenset  # of (state, town casefolded)
    states: frozenset
    centers: Tuple[Tuple[str, str, float], ...]


def _key(name: str) -> str:
    return " ".join(name.replace(".", "").split()).casefold()


class LocationFilter:
    """The metros of ``locations.json`` and the Census places they are measured on."""

    def __init__(self, config: Dict[str, Any], gazetteer: Gazetteer):
        self.gazetteer = gazetteer
        self.metros: List[Metro] = []
        for raw in config.get("metros", []):
            towns = frozenset((state.upper(), _key(town))
                              for state, names in (raw.get("towns") or {}).items() for town in names)
            centers = tuple((state.upper(), town, float(radius)) for state, town, radius in raw.get("centers") or [])
            self.metros.append(Metro(raw["name"], int(raw["tier"]), bool(raw.get("home")), towns,
                                     frozenset(s.upper() for s in raw.get("states") or []), centers))
        # Best tier first, so a town two metros accept is credited to the better one.
        self.metros.sort(key=lambda m: m.tier)
        self.states_in_scope = {state for m in self.metros
                                for state in [*m.states, *(s for s, _ in m.towns), *(c[0] for c in m.centers)]}
        # Towns the file names, by name alone, for boards that give a town and no state.
        self.named_towns: Dict[str, set] = {}
        for metro in self.metros:
            for state, town in [*metro.towns, *((c[0], _key(c[1])) for c in metro.centers)]:
                self.named_towns.setdefault(town, set()).add(state)

    def _with_states(self, text: str) -> str:
        """Give a state to each bare town in *text* that ``locations.json`` names in one state only."""
        parts = []
        for part in text.split(";"):
            part = part.strip()
            states = self.named_towns.get(_key(part), ())
            parts.append(f"{part}, {next(iter(states))}" if len(states) == 1 else part)
        return "; ".join(parts)

    # ── One place ────────────────────────────────────────────────────────────

    def _distance(self, state: str, town: str, center: Tuple[str, str, float]) -> Optional[float]:
        here = self.gazetteer.point(state, town)
        there = self.gazetteer.point(center[0], center[1])
        if not here or not there:
            return None
        return math.hypot(here[0] - there[0], here[1] - there[1]) * MILES_PER_UNIT

    def _names(self, state: str, towns: Sequence[str]) -> List[str]:
        """Return the names worth trying for one place: each of *towns* and its other spellings.

        A name that is not a town at all ("Nationwide", "Field Assignment",
        the state's own name) is left out, so the place counts as naming only
        its state. "Greater Los Angeles Area" also tries "Los Angeles", "Saint
        Louis Park" also "St. Louis Park", "Tampa-H Frank" also "Tampa".
        """
        names: List[str] = []
        for town in towns:
            town = _LEADING_SYMBOLS.sub("", town).strip()
            if not town or _VAGUE_TOWN.search(town):
                continue
            if town.casefold() == places.STATES.get(state, "").casefold() and not self.gazetteer.point(state, town):
                continue  # "Florida, FL" names the state twice; "New York, NY" names a city.
            tries = [town, _AROUND.sub("", town).strip()]
            tries += [re.sub(r"^Saint\b", "St.", t, flags=re.IGNORECASE) for t in tries]
            tries += [re.sub(r"^St\.?\s", "Saint ", t, flags=re.IGNORECASE) for t in tries]
            tries += [t.replace(" ", "-") for t in tries if t.count(" ") == 1]
            if "-" in town:
                tries.append(town.split("-")[0].strip())
            for name in tries:
                if name and name not in names:
                    names.append(name)
        return names

    def metro_of(self, state: str, towns: Sequence[str]) -> Tuple[Optional[Metro], str, str]:
        """Return ``(metro, town, why)`` for a place, trying each of its *towns* names.

        *towns* are the candidate names the text gave for one place in *state*
        ("Empire State Building", "New York"). The metro is None when no metro
        accepts any of them.
        """
        # Every way a metro can accept the place, best first: the better tier,
        # then a listed town before a nearby one before a whole-state rule.
        found: List[Tuple[int, int, Metro, str, str]] = []
        for metro in self.metros:
            for town in towns:
                if (state, _key(town)) in metro.towns:
                    found.append((metro.tier, 0, metro, town, f"{town}, {state} is listed under {metro.name}"))
                    break
            else:
                near = [(miles, town, center) for town in towns for center in metro.centers
                        for miles in [self._distance(state, town, center)] if miles is not None and miles <= center[2]]
                if near:
                    miles, town, center = min(near, key=lambda n: n[0])
                    found.append((metro.tier, 1, metro, town,
                                  f"{town}, {state} is {miles:.0f} miles from {center[1]}, {center[0]} "
                                  f"(within {center[2]:.0f}) in {metro.name}"))
                elif state in metro.states and towns:
                    found.append((metro.tier, 2, metro, towns[0], f"all of {state} counts as {metro.name}"))
        if not found:
            return None, (towns[0] if towns else ""), ""
        _, _, metro, town, why = min(found, key=lambda f: (f[0], f[1]))
        return metro, town, why

    # ── A whole location text ────────────────────────────────────────────────

    def check(self, text: Optional[str]) -> Verdict:
        """Return the verdict for a posting's location *text*."""
        text = " ".join((text or "").split())
        if not text:
            return Verdict(UNKNOWN, reason="no location given")
        located = places.parse(self._with_states(_normalize(text)), self.gazetteer)
        best: Optional[Verdict] = None
        misses: List[str] = []
        state_only: List[str] = []
        for state, towns in located.raw:
            towns = self._names(state, towns)
            if not towns:
                (state_only if state in self.states_in_scope else misses).append(state)
                continue
            metro, town, why = self.metro_of(state, towns)
            if metro is None:
                # A county is not a town: it may or may not be near a metro.
                (state_only if _COUNTY.search(town) and state in self.states_in_scope else misses).append(
                    f"{town}, {state}")
                continue
            found = Verdict(IN_SCOPE, metro.tier, metro.name, f"{_title(town)}, {state}", why, metro.home)
            if best is None or found.tier < best.tier:
                best = found
        if best is not None:
            return best
        if located.remote:
            return Verdict(REMOTE, reason="the text says remote")
        if located.abroad and not state_only and not misses:
            # "Birmingham, United Kingdom +3": the place named is abroad, whatever the others are.
            return Verdict(OUT_OF_SCOPE, reason="outside the United States")
        if state_only or located.vague or located.more:
            what = ("names only a state or county: " + ", ".join(state_only)) if state_only else "names no single place"
            return Verdict(UNKNOWN, reason=f"{what} ({text!r})")
        if misses:
            return Verdict(OUT_OF_SCOPE, reason="no accepted metro covers " + "; ".join(misses))
        if located.abroad:
            return Verdict(OUT_OF_SCOPE, reason="outside the United States")
        return Verdict(UNKNOWN, reason=f"could not place {text!r}")

    def keep(self, verdict: Verdict, policy: Optional[Dict[str, Any]] = None) -> bool:
        """Return True if *policy* lets a posting with this *verdict* into an alert."""
        policy = {**DEFAULT_POLICY, **(policy or {})}
        if verdict.status == IN_SCOPE:
            return verdict.tier in policy["tiers"]
        if verdict.status == REMOTE:
            return bool(policy["allow_remote"])
        if verdict.status == UNKNOWN:
            return bool(policy["allow_unknown"])
        return not policy["drop_out_of_scope"]


# Symbols a board puts before a place ("🔍 Denver").
_LEADING_SYMBOLS = re.compile(r"^[^A-Za-z0-9]+")
# What stands where a town should but is not one.
_VAGUE_TOWN = re.compile(
    r"\b(?:nationwide|statewide|various|multiple|several|locations?|assignment|field|region(?:al|s)?|tbd|"
    r"anywhere|travel|project\s+sites?|job\s*sites?)\b", re.IGNORECASE)
# "Greater Los Angeles Area", "Detroit Metro", "Raleigh Area".
_AROUND = re.compile(r"^greater\s+|\s+(?:metro(?:politan)?(?:\s+area)?|area)$", re.IGNORECASE)
_COUNTY = re.compile(r"\bcount(?:y|ies)\b", re.IGNORECASE)


def _title(town: str) -> str:
    """Return *town* as written, or capitalised when the text shouted or whispered it."""
    return town.title() if town.isupper() or town.islower() else town


# A bare "New York" on a job board is the city far more often than the state.
_BARE_CITIES = {"new york": "New York, NY", "new york city": "New York, NY", "nyc": "New York, NY",
                "new york metro": "New York, NY", "new york metro area": "New York, NY",
                "greater new york": "New York, NY", "greater new york city area": "New York, NY",
                "greater boston": "Boston, MA", "greater boston area": "Boston, MA",
                "washington dc metro": "Washington, DC", "washington dc metro area": "Washington, DC",
                "dc metro": "Washington, DC", "greater los angeles": "Los Angeles, CA",
                "greater los angeles area": "Los Angeles, CA", "northern new jersey": "Newark, NJ",
                "northern virginia": "Arlington, VA", "washington dc": "Washington, DC", "nyc-all boros": "New York, NY", "all boroughs": "New York, NY",
                "manhattan": "New York, NY", "brooklyn": "New York, NY", "queens": "New York, NY",
                "bronx": "New York, NY", "the bronx": "New York, NY", "staten island": "New York, NY"}
# Styles that use "|" or "." between country, state and town, read before the text is split into places:
# "US | NY | New York - 32 Old Slip", "US.FL.Orlando.482 S Keller Rd", "Houston, US-TX, United States".
_BARRED = re.compile(r"^([A-Z]{2})\s*\|\s*([A-Z]{2})\s*\|\s*(.+?)(?:\s+-\s+.*)?$")
_DOTTED = re.compile(r"^US\.([A-Z]{2})\.(.+?)(?:\.\s*\d.*)?$")
_US_STATE_CODE = re.compile(r"^(.+?),\s*US-([A-Z]{2})\b.*$")
_TOWN_STATE_RUN = re.compile(r"\s*([A-Z][A-Za-z.']*(?:\s+[A-Z][a-z.']+)*?)\s+([A-Z]{2})(?=\s|$)")
_TOWN_DASH_STATE = re.compile(r"^([A-Za-z][A-Za-z .']+?)-([A-Z]{2})$")
# "Minneapolis/St Paul, MN": two towns sharing one state.
_TWIN_TOWNS = re.compile(r"^([A-Za-z][A-Za-z .']+?)\s*/\s*([A-Za-z][A-Za-z .']+?),\s*([A-Z]{2})$")
_LABEL = re.compile(r"^(?:work\s+)?location\s*:?\s+", re.IGNORECASE)
_HOME_COUNTRY = re.compile(r",?\s*\b(?:USA|U\.S\.A\.|United States(?: of America)?)\s*$", re.IGNORECASE)
_COUNTRY_CODES = {"CA": "Canada", "GB": "United Kingdom", "UK": "United Kingdom", "AU": "Australia", "IN": "India",
                  "MX": "Mexico", "DE": "Germany", "IE": "Ireland", "SG": "Singapore", "AE": "United Arab Emirates"}


def _restyle(text: str) -> str:
    """Rewrite one whole location text written country-first into "Town, ST" (or "Town, Country")."""
    text = _LABEL.sub("", text.strip())
    barred = _BARRED.match(text)
    if barred:
        country, region, town = barred.groups()
        return f"{town}, {region}" if country == "US" else f"{town}, {_COUNTRY_CODES.get(country, country)}"
    dotted = _DOTTED.match(text)
    if dotted and dotted.group(1) in places.STATES:
        return f"{dotted.group(2).strip()}, {dotted.group(1)}"
    if not re.search(r"[,;|/]", text):
        run = [(m.group(1), m.group(2)) for m in _TOWN_STATE_RUN.finditer(text) if m.group(2) in places.STATES]
        if len(run) >= 2 and _TOWN_STATE_RUN.sub("", text).strip() == "":
            return "; ".join(f"{town.strip()}, {state}" for town, state in run)
    coded = _US_STATE_CODE.match(text)
    if coded and coded.group(2) in places.STATES:
        return f"{coded.group(1).strip()}, {coded.group(2)}"
    return text


def _normalize_one(part: str) -> str:
    part = part.strip()
    if _key(part) in _BARE_CITIES:
        return _BARE_CITIES[_key(part)]
    homeless = _HOME_COUNTRY.sub("", part).strip(" ,")
    if homeless != part and _key(homeless) in _BARE_CITIES:
        return _BARE_CITIES[_key(homeless)]
    twins = _TWIN_TOWNS.match(part)
    if twins and twins.group(3) in places.STATES:
        return f"{twins.group(1).strip()}, {twins.group(3)}; {twins.group(2).strip()}, {twins.group(3)}"
    joined = _TOWN_DASH_STATE.match(part)
    if joined and joined.group(2) in places.STATES:
        return f"{joined.group(1).strip()}, {joined.group(2)}"
    dashed = _DASHED_US.match(part)
    if dashed and dashed.group(1).upper() in places.STATES:
        return f"{dashed.group(2).strip()}, {dashed.group(1).upper()}"
    first = _STATE_FIRST.match(part)
    if first and first.group(1) in places.STATES and "," not in part:
        return f"{first.group(2).strip()}, {first.group(1)}"
    if "," not in part:
        bare = _NO_COMMA.match(part)
        if bare and bare.group(2) in places.STATES and not _VAGUE_WORDS.search(bare.group(1)):
            return f"{bare.group(1).strip(' -')}, {bare.group(2)}"
    # A longer text that holds a "City, ST" somewhere: keep just that.
    if part.count(",") >= 1 and (" - " in part or "(" in part or ":" in part):
        inner = [(m.group(1).strip(" -"), m.group(2)) for m in _CITY_STATE.finditer(part) if m.group(2) in places.STATES]
        if len(inner) == 1:
            city = re.split(r"\s[-–]\s|:\s*", inner[0][0])[-1].strip()
            return f"{city}, {inner[0][1]}"
    return part


def _normalize(text: str) -> str:
    """Rewrite job-board location styles :mod:`dustpan.site.places` doesn't read into "Town, ST"."""
    # "/" and " & " separate places on some boards ("New York, NY / Newark, NJ").
    text = _restyle(text)
    text = re.sub(r"\s+/\s+|\s+&\s+(?=[A-Z][a-z]+,\s*[A-Z]{2}\b)", "; ", text)
    return "; ".join(_normalize_one(part) for part in re.split(r"[;|]", text) if part.strip())


@lru_cache(maxsize=None)
def _load(path: str) -> LocationFilter:
    from .site import geo

    config = json.loads(Path(path).read_text(encoding="utf-8"))
    return LocationFilter(config, Gazetteer(geo.load_places()))


def default_filter(path: Path | str = LOCATIONS_PATH) -> LocationFilter:
    """Return the filter for ``locations.json`` (read once per process)."""
    return _load(str(path))


def check(text: Optional[str]) -> Verdict:
    """Return the verdict for *text* under the repository's ``locations.json``."""
    return default_filter().check(text)


def load_policy(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return ``LOCATION_POLICY`` from ``config.json`` (or *config*), filled with defaults."""
    if config is None:
        from .config import load_config

        config = load_config()
    return {**DEFAULT_POLICY, **(config.get("LOCATION_POLICY") or {})}


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print('usage: python -m dustpan.location_filter "Hauppauge, NY" ["Another, ST" ...]')
        return 2
    flt, policy = default_filter(), load_policy()
    for text in args:
        verdict = flt.check(text)
        tier = f" tier {verdict.tier} ({verdict.metro})" if verdict.tier else ""
        kept = "kept" if flt.keep(verdict, policy) else "dropped"
        print(f"{text!r}: {verdict.status}{tier} -> {kept}")
        if verdict.place:
            print(f"    shown as: {verdict.place}")
        print(f"    why: {verdict.reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
