"""Registry of the raw job-history files and the time window each one covers.

Each JSON file is an *epoch*: a stretch of scraping that starts when the file was
created (or wiped) and ends when it was archived. The epoch boundaries are pinned
here. Postings are stamped ISO ``YYYY-MM-DD`` (a bare ``M/D`` from an older file is
resolved forward from its epoch's first day).

This deployment has one epoch so far: ``storage.json``, whose first scrape (on or
after 2026-12-13) records the live backlog as ``"N/A"`` seed rows.

Archiving a year (``python archive_season.py <label>``) means adding a :class:`Source` for the new file and moving
``STORAGE``'s ``epoch_start`` forward; :func:`iter_sources` warns about any file in
``prev_years/`` that nobody registered.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PREV_YEARS_DIR = REPO_ROOT / "prev_years"


@dataclass(frozen=True)
class Source:
    """One raw job-history file and the calendar window it covers.

    Attributes:
        label: Short name for the epoch, used as a column value in the dataset.
        path: Location of the JSON file.
        epoch_start: First day the file could contain. Bare ``M/D`` dates are
            resolved forward from this day, and ``"N/A"`` dates collapse onto it.
        epoch_end: Last day the file can contain, or ``None`` for the live file
            (which runs up to today).
    """

    label: str
    path: Path
    epoch_start: date
    epoch_end: date | None = None

    def resolved_end(self, today: date | None = None) -> date:
        """Return :attr:`epoch_end`, falling back to *today* for the live file."""
        return self.epoch_end or today or date.today()


# This deployment's history starts with its first scrape; archive_season.py adds
# a Source here each time it moves storage.json into prev_years/.
STORAGE = Source(
    label="2027",
    path=REPO_ROOT / "storage.json",
    epoch_start=date(2026, 12, 13),
    epoch_end=None,
)

SOURCES: List[Source] = [STORAGE]


def iter_sources(sources: List[Source] | None = None) -> List[Source]:
    """Return the sources that exist on disk, warning about gaps.

    Args:
        sources: Sources to check. Defaults to :data:`SOURCES`.

    Returns:
        The subset whose files are present.
    """
    sources = sources or SOURCES
    registered = {s.path for s in sources}

    if PREV_YEARS_DIR.is_dir():
        for path in sorted(PREV_YEARS_DIR.glob("*.json")):
            if path not in registered:
                logger.warning(
                    "%s is not registered in dustpan.analytics.sources; it will be "
                    "skipped. Add a Source for it to include it.",
                    path.name,
                )

    present = []
    for source in sources:
        if source.path.exists():
            present.append(source)
        else:
            logger.warning("Source %s missing at %s", source.label, source.path)
    return present
