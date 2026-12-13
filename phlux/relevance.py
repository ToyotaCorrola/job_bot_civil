"""Decide whether an internship is in Maysara's field, from its title, employer and description.

Big firms post interns in accounting, HR, marketing, IT and legal next to the
engineering ones. Every internship is put in one of four classes:

* ``strong``: the title (or the degree its description asks for) names an
  in-scope discipline, or says engineering at an engineering employer.
* ``generic``: no discipline words and nothing excluded ("Summer Intern 2027"),
  at an employer whose sector is an AEC or public-works one. Shown labelled
  "discipline not stated".
* ``adjacent``: data, analytics, Python, planning or policy work at such an
  employer. Shown labelled "adjacent".
* ``excluded``: everything else. Stored, so counts stay honest, but never emailed.

Every keyword lives in ``relevance.json``; this module only applies them, in the
order that file's ``_about`` spells out. A :class:`Verdict` carries the reasons,
so a wrong call can be traced to the keyword that made it::

    python -m phlux.relevance "Project Controls Intern" --sector construction
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
RELEVANCE_PATH = REPO_ROOT / "relevance.json"
INDUSTRIES_PATH = REPO_ROOT / "industries.csv"

STRONG = "strong"
GENERIC = "generic"
ADJACENT = "adjacent"
EXCLUDED = "excluded"
# The classes an alert includes.
INCLUDED = (STRONG, GENERIC, ADJACENT)

ENGINEERING = "engineering"
DATA_ANALYTICS = "data_analytics"

_ENGINEER_WORD = re.compile(r"\bengineer(?:s|ing)?\b", re.IGNORECASE)
# Words before a field name that make it the degree a posting asks for:
# "pursuing a degree in Civil Engineering", "Civil or Environmental Engineering majors".
_DEGREE_CONTEXT = re.compile(
    r"\b(?:degree|degrees|major|majors|majoring|studying|pursuing|enrolled|enrollment|coursework|curriculum"
    r"|bachelor'?s?|master'?s?|b\.?s\.?|undergraduate|student|students|program|background|field of study)\b",
    re.IGNORECASE,
)
DEGREE_WINDOW = 170


@dataclass(frozen=True)
class Verdict:
    """How one internship was classified.

    Attributes:
        label: ``strong``, ``generic``, ``adjacent`` or ``excluded``.
        discipline: The badge key (``structural``, ``water``, …), ``engineering``
            for an engineering title naming no discipline, ``data_analytics``
            for adjacent work, else "".
        reasons: What decided it, most decisive first.
    """

    label: str
    discipline: str = ""
    reasons: Tuple[str, ...] = ()

    @property
    def included(self) -> bool:
        return self.label in INCLUDED


def _compile(keywords: Iterable[str], case_sensitive: bool = False) -> Optional[re.Pattern]:
    """Return one pattern matching any of *keywords* as whole words (``*`` = any ending)."""
    parts = []
    for keyword in keywords:
        keyword = " ".join(keyword.split())
        if not keyword:
            continue
        body = re.escape(keyword).replace(r"\*", r"\w*").replace(r"\ ", r"[\s/&,+-]+")
        parts.append(body)
    if not parts:
        return None
    # Longest first, so "project controls" is reported rather than a shorter overlap.
    parts.sort(key=len, reverse=True)
    return re.compile(r"(?<![\w])(?:" + "|".join(parts) + r")(?![\w])", 0 if case_sensitive else re.IGNORECASE)


def _hit(pattern: Optional[re.Pattern], text: str) -> str:
    match = pattern.search(text) if pattern else None
    return match.group(0) if match else ""


class Classifier:
    """The keyword lists of ``relevance.json``, compiled."""

    def __init__(self, config: Dict):
        self.config = config
        self.generic_sectors = set(config.get("generic_sectors", []))
        self.adjacent_sectors = set(config.get("adjacent_sectors", []))
        self.engineering_sectors = set(config.get("engineering_sectors", self.generic_sectors))
        self.role_phrases = [(name, _compile(words)) for name, words in config.get("role_phrases", {}).items()]
        self.disciplines = [(name, _compile(words)) for name, words in config.get("disciplines", {}).items()]
        self.other = _compile(config.get("other_disciplines", []))
        self.adjacent = _compile(config.get("adjacent", []))
        self.adjacent_cs = _compile(config.get("adjacent_case_sensitive", []), case_sensitive=True)
        self.excluded = _compile(config.get("excluded", []))
        self.excluded_cs = _compile(config.get("excluded_case_sensitive", []), case_sensitive=True)
        self.soft = _compile(config.get("soft_excluded", []))
        self.degree_fields = [(name, _compile(words)) for name, words in config.get("degree_fields", {}).items()]
        self.labels: Dict[str, str] = dict(config.get("labels", {}))

    # ── Pieces ───────────────────────────────────────────────────────────────

    def discipline_of(self, title: str) -> Tuple[str, str]:
        """Return ``(discipline, keyword)`` for the first discipline a *title* names, else ``("", "")``."""
        for name, pattern in self.role_phrases:
            hit = _hit(pattern, title)
            if hit:
                # A role phrase can sit beside a more specific field ("Field Engineer - Bridges").
                specific = next(((n, h) for n, p in self.disciplines for h in [_hit(p, title)]
                                 if h and n not in (name, "civil", "construction")), None)
                return specific or (name, hit)
        for name, pattern in self.disciplines:
            hit = _hit(pattern, title)
            if hit:
                return name, hit
        return "", ""

    def described_fields(self, description: str) -> List[str]:
        """Return the in-scope fields a *description* asks a degree in, in the order of ``degree_fields``.

        Only a field named just after a degree word counts ("pursuing a
        Bachelor's in Civil or Environmental Engineering"), so a firm's
        boilerplate about its water and transportation work is not a signal.
        """
        if not description:
            return []
        windows = [description[m.end():m.end() + DEGREE_WINDOW] for m in _DEGREE_CONTEXT.finditer(description)]
        return [name for name, pattern in self.degree_fields if any(pattern.search(w) for w in windows)]

    def label_of(self, discipline: str) -> str:
        """Return the badge text for a discipline key."""
        return self.labels.get(discipline, discipline.replace("_", " "))

    # ── The decision ─────────────────────────────────────────────────────────

    def classify(self, title: str, sector: str = "", description: str = "",
                 fields: Sequence[str] = ()) -> Verdict:
        """Classify one internship.

        Args:
            title: The posting's title (a leading ⭐️ is ignored).
            sector: Its company's ``Sector`` in ``industries.csv`` ("" if untagged).
            description: The posting's text, when the board sends it.
            fields: Degree fields already read from the description
                (:meth:`described_fields`), for postings stored without their text.
        """
        title = " ".join(title.replace("⭐️", " ").split())
        fields = list(fields) or self.described_fields(description)

        for name, pattern in self.role_phrases:
            hit = _hit(pattern, title)
            if hit:
                discipline, _ = self.discipline_of(title)
                return Verdict(STRONG, discipline or name, (f"title names the role {hit!r}",))

        excluded = _hit(self.excluded, title) or _hit(self.excluded_cs, title)
        if excluded:
            return Verdict(EXCLUDED, "", (f"title says {excluded!r}, a function outside the field",))

        discipline, keyword = self.discipline_of(title)
        if discipline:
            return Verdict(STRONG, discipline, (f"title names {keyword!r} ({self.label_of(discipline)})",))

        other = _hit(self.other, title)
        if other:
            return Verdict(EXCLUDED, "", (f"title names {other!r}, a discipline not asked for",))

        adjacent = _hit(self.adjacent, title) or _hit(self.adjacent_cs, title)
        if adjacent:
            if sector in self.adjacent_sectors:
                return Verdict(ADJACENT, DATA_ANALYTICS,
                               (f"title names {adjacent!r}, adjacent work", f"employer sector {sector} is in scope"))
            return Verdict(EXCLUDED, "", (f"title names {adjacent!r}, adjacent work",
                                          f"but employer sector {sector or 'unknown'} is not an AEC or public-works one"))

        if _ENGINEER_WORD.search(title):
            if fields:
                return Verdict(STRONG, fields[0], ("title says engineering",
                                                   f"description asks for a degree in {', '.join(fields)}"))
            if sector in self.engineering_sectors:
                return Verdict(STRONG, ENGINEERING, ("title says engineering and names no other discipline",
                                                     f"employer sector {sector} is in scope"))
            return Verdict(EXCLUDED, "", ("title says engineering without a discipline",
                                          f"and employer sector {sector or 'unknown'} is not an engineering one"))

        soft = _hit(self.soft, title)
        if soft:
            if fields:
                return Verdict(STRONG, fields[0], (f"title says {soft!r}, usually outside the field",
                                                   f"but the description asks for a degree in {', '.join(fields)}"))
            return Verdict(EXCLUDED, "", (f"title says {soft!r} and names no discipline",
                                          "and no description asks for an in-scope degree"))

        if fields:
            return Verdict(STRONG, fields[0], ("title names no discipline",
                                               f"but the description asks for a degree in {', '.join(fields)}"))
        if sector in self.generic_sectors:
            return Verdict(GENERIC, "", ("title names no discipline and nothing excluded",
                                         f"employer sector {sector} is an AEC or public-works one"))
        return Verdict(EXCLUDED, "", ("title names no discipline",
                                      f"and employer sector {sector or 'unknown'} is not an AEC or public-works one"))


@lru_cache(maxsize=None)
def _load(path: str) -> Classifier:
    return Classifier(json.loads(Path(path).read_text(encoding="utf-8")))


def default_classifier(path: Path | str = RELEVANCE_PATH) -> Classifier:
    """Return the classifier for ``relevance.json`` (read once per process)."""
    return _load(str(path))


def classify(title: str, sector: str = "", description: str = "", fields: Sequence[str] = ()) -> Verdict:
    """Classify a title under the repository's ``relevance.json``."""
    return default_classifier().classify(title, sector, description, fields)


def classify_posting(posting, sector: str = "") -> Verdict:
    """Classify a :class:`phlux.models.Posting`, using its description when it has one."""
    return classify(posting.title, sector, getattr(posting, "description", "") or "")


def described_fields(description: str) -> List[str]:
    """Return the in-scope degree fields *description* asks for (see :meth:`Classifier.described_fields`)."""
    return default_classifier().described_fields(description)


def load_sectors(path: Path | str = INDUSTRIES_PATH) -> Dict[str, str]:
    """Return ``{company name: Sector}`` from ``industries.csv`` ({} if the file is missing)."""
    path = Path(path)
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {row["Name"].strip(): (row.get("Sector") or "").strip() for row in csv.DictReader(f) if row.get("Name")}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m phlux.relevance", description="Classify internship titles.")
    parser.add_argument("titles", nargs="+", help="one or more titles")
    parser.add_argument("--sector", default="", help="the employer's Sector from industries.csv")
    parser.add_argument("--description", default="", help="the posting's text, if any")
    args = parser.parse_args(argv)
    classifier = default_classifier()
    for title in args.titles:
        verdict = classifier.classify(title, args.sector, args.description)
        badge = f" [{classifier.label_of(verdict.discipline)}]" if verdict.discipline else ""
        print(f"{title!r}: {verdict.label}{badge}")
        for reason in verdict.reasons:
            print(f"    - {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
