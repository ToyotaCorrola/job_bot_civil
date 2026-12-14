"""Where candidate companies come from: two hand-kept seed files in ``discovery/``.

A source is anything with a ``name`` and a ``candidates()`` method returning
:class:`Candidate` objects, so another list can be added without touching the
rest of discovery. No source reads the network: discovery only checks the
companies a person has written down.

:class:`EnrSeedFile` reads ``discovery/enr-seeds.csv``, copied by hand from
published industry rankings (ENR's Top 500 Design Firms, Top 400 Contractors
and the like). Its header is ``name,website,enr_list,rank,hq,offices``:
``enr_list`` is free text naming the ranking, ``rank`` may be blank, and
``offices`` is a ``|``-separated list of metros. Its candidates come out best
rank first, unranked ones last, which is the order discovery checks and
reports them in.

:class:`SeedFile` reads ``discovery/seeds.txt``, where the owner drops
companies heard about elsewhere and not yet verified, one ``Name,website`` per
line.
"""
from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Protocol

from .names import name_key, registrable_domain

logger = logging.getLogger(__name__)

ENR_COLUMNS = ("name", "website", "enr_list", "rank", "hq", "offices")


@dataclass
class Candidate:
    """A company that might be worth tracking.

    ``source`` names the seed file it came from ("enr", "seeds", or both
    joined by "+"). ``enr_list``, ``rank``, ``hq`` and ``offices`` are what
    ``enr-seeds.csv`` says of it, blank for a company from ``seeds.txt``.
    """

    name: str
    website: str
    source: str
    enr_list: str = ""
    rank: Optional[int] = None
    hq: str = ""
    offices: List[str] = field(default_factory=list)
    former_names: List[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return candidate_key(self.name, self.website)


def candidate_key(name: str, website: str) -> str:
    """Return a company's identity across runs and sources: its website's domain, else its name."""
    domain = registrable_domain(website) if website else ""
    return domain or f"name:{name_key(name)}"


class Source(Protocol):
    name: str

    def candidates(self) -> List[Candidate]:
        ...


def _data_lines(path: Path) -> List[str]:
    """Return a seed file's lines without blank ones and ``#`` comments."""
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


class SeedFile:
    """Companies listed by hand in a ``Name,website`` file (``#`` starts a comment)."""

    name = "seeds"

    def __init__(self, path: Path):
        self.path = Path(path)

    def candidates(self) -> List[Candidate]:
        if not self.path.exists():
            return []
        found = []
        for row in csv.reader(_data_lines(self.path)):
            name = row[0].strip() if row else ""
            if not name:
                continue
            website = row[1].strip() if len(row) > 1 else ""
            found.append(Candidate(name=name, website=website, source="seeds"))
        return found


def parse_rank(text: str) -> Optional[int]:
    """Return a ranking position as a number ("12", "#12", "12 "), or None when blank or unreadable."""
    digits = text.strip().lstrip("#").strip()
    return int(digits) if digits.isdigit() else None


class EnrSeedFile:
    """Companies copied by hand from industry rankings into ``enr-seeds.csv`` (``#`` starts a comment)."""

    name = "enr"

    def __init__(self, path: Path):
        self.path = Path(path)

    def candidates(self) -> List[Candidate]:
        """Return the file's companies, best rank first and unranked ones last (file order within a tie)."""
        if not self.path.exists():
            return []
        found = []
        for row in csv.DictReader(_data_lines(self.path)):
            cells = {column: (row.get(column) or "").strip() for column in ENR_COLUMNS}
            if not cells["name"]:
                continue
            rank = parse_rank(cells["rank"])
            if cells["rank"] and rank is None:
                logger.warning("%s: rank %r of %s is not a number; treated as unranked",
                               self.path.name, cells["rank"], cells["name"])
            found.append(Candidate(
                name=cells["name"],
                website=cells["website"],
                source="enr",
                enr_list=cells["enr_list"],
                rank=rank,
                hq=cells["hq"],
                offices=[office.strip() for office in cells["offices"].split("|") if office.strip()],
            ))
        return sorted(found, key=rank_order)


def rank_order(candidate: Candidate) -> tuple:
    """Sort key putting ranked companies first, best rank first, and unranked ones after them."""
    return (candidate.rank is None, candidate.rank or 0)


def gather(sources: Iterable[Source]) -> List[Candidate]:
    """Return every source's candidates, each company once (by domain, then name).

    A company in two sources keeps the record of the source listed first and
    names both ("enr+seeds"), so the ranking file should come before the plain
    seed file: its record says more.
    """
    seen: Dict[str, Candidate] = {}
    by_name: Dict[str, Candidate] = {}
    for source in sources:
        for candidate in source.candidates():
            twin = seen.get(candidate.key) or by_name.get(name_key(candidate.name))
            if twin is not None:
                if candidate.source not in twin.source.split("+"):
                    twin.source += f"+{candidate.source}"
                continue
            seen[candidate.key] = candidate
            by_name[name_key(candidate.name)] = candidate
    return list(seen.values())
