"""Tell which class years an internship is open to, from its title and description.

Maysara is a first-year student (graduating May 2029), so for Summer 2027 she
is a rising sophomore. Many AEC internships say "rising junior or senior" or
"junior standing required"; she cannot take those yet. Others say outright that
first- and second-year students are welcome. Like :mod:`dustpan.early_career`,
this reads only high-confidence phrases and returns the sentence that decided
it, so a person can see why:

* ``underclass``: "freshman", "sophomore", "first-year", "rising sophomore",
  "all class years", "any year", "exploratory", "discovery program", "early
  insight", or a graduation window that reaches her year.
* ``upperclass``: "rising junior", "rising senior", "junior or senior", "must
  have completed your sophomore/junior year", "junior/senior standing", "final
  year", "penultimate year", or a graduation window that ends before her year
  ("graduating in 2027 or 2028").

A phrase just after a negation ("not limited to rising seniors") does not
count. When a posting says both ("sophomores, juniors and seniors"), it is open
to underclassmen. Most postings say neither, and get no label.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from .early_career import _sentence

UNDERCLASS = "underclass"
UPPERCLASS = "upperclass"
# The year Maysara graduates: a posting that wants graduates of an earlier year is out of reach.
GRADUATION_YEAR = 2029

# Upperclass wording that itself contains "sophomore": finishing sophomore year makes a rising junior.
_COMPLETED = (r"(?:must |should |will )?(?:have |has |having )?complet(?:ed|ion of|ing)\s+(?:of\s+)?(?:at least\s+)?"
              r"(?:your|their|his or her|the|a|his/her)?\s*")
_UPPER = re.compile(
    r"\brising\s+(?:juniors?|seniors?)\b"
    r"|\bjuniors?\s*(?:or|and|/|&)\s*seniors?\b"
    r"|\b(?:junior|senior)[- ](?:level\s+)?(?:standing|status)\b"
    r"|\b(?:junior|senior)[- ]year\s+(?:standing|status|students?)\b"
    r"|\b(?:current|incoming|entering)\s+(?:juniors?|seniors?)\b"
    r"|\b" + _COMPLETED + r"(?:sophomore|junior|second|third|2nd|3rd)[- ]year\b"
    r"|\b" + _COMPLETED + r"(?:two|three|2|3)\s+(?:full\s+)?years\b"
    r"|\b(?:final|last|penultimate|fourth|4th)[- ]year\b"
    r"|\b(?:third|3rd)[- ]year\s+(?:or|and|/)\s+(?:fourth|4th|above|higher|later)\b"
    r"|\bupper[- ]?class(?:men|man|person|level)?\b"
    r"|\bupper[- ]level\s+(?:undergraduate|student)s?\b",
    re.IGNORECASE,
)
_UNDER = re.compile(
    r"\bfreshm[ae]n\b|\bsophomores?\b|\bfirst[- ]years?\b(?!\s+(?:of|in|with|on)\b)|\bsecond[- ]years?\b(?!\s+(?:of|in|with|on)\b)"
    r"|\b(?:1st|2nd)[- ]year\s+(?:students?|undergraduates?)\b"
    r"|\brising\s+sophomores?\b|\ball\s+class\s+(?:years|levels|standings)\b|\bany\s+(?:class\s+)?year\b"
    r"|\ball\s+(?:academic\s+)?(?:years|levels)\s+(?:are\s+)?(?:welcome|eligible|encouraged|considered)\b"
    r"|\bundergraduate\s+students?\s+(?:at|of)\s+(?:any|all)\s+levels?\b|\bunder[- ]?class(?:men|man)\b"
    r"|\bexploratory\b|\bdiscovery\s+program\b|\bearly\s+insights?\b|\bearly\s+(?:id|identification)\b",
    re.IGNORECASE,
)
# "graduating in 2027 or 2028", "expected graduation date between December 2027 and June 2028".
_GRADUATION = re.compile(
    r"\b(?:graduat(?:e|es|ing|ion)|class of)\b[^.;\n]{0,90}?\b(20\d\d)\b(?:[^.;\n]{0,40}?\b(20\d\d)\b)?",
    re.IGNORECASE,
)
# A negation just before the phrase: "not limited to rising seniors".
_NEGATED = re.compile(r"\b(?:not|no|isn't|aren't|need not|don't|without|regardless)\b[^.;\n]{0,40}$", re.IGNORECASE)


def _matches(pattern: re.Pattern, text: str) -> List[re.Match]:
    return [m for m in pattern.finditer(text) if not _NEGATED.search(text[max(0, m.start() - 45):m.start()])]


def _graduation(text: str, graduation_year: int) -> Tuple[List[re.Match], List[re.Match]]:
    """Return the graduation windows that end before *graduation_year*, and those that reach it."""
    early, reach = [], []
    for match in _matches(_GRADUATION, text):
        years = [int(y) for y in match.groups() if y]
        (reach if max(years) >= graduation_year else early).append(match)
    return early, reach


def standing(title: str, description: str = "", graduation_year: int = GRADUATION_YEAR) -> Tuple[str, str]:
    """Return ``(label, line)``: who a posting is open to, and the sentence that says so.

    *label* is ``"underclass"``, ``"upperclass"`` or "" when the posting does not say.
    """
    for text in (title, description):
        if not text:
            continue
        upper = _matches(_UPPER, text)
        # Read for underclass wording with the upperclass phrases blanked out, so the
        # "sophomore" in "completed your sophomore year" is not counted twice.
        blanked = list(text)
        for m in _UPPER.finditer(text):
            blanked[m.start():m.end()] = " " * (m.end() - m.start())
        under = _matches(_UNDER, "".join(blanked))
        early, reach = _graduation(text, graduation_year)
        if under:
            return UNDERCLASS, _sentence(text, under[0].start(), under[0].end())
        if reach and not upper:
            return UNDERCLASS, _sentence(text, reach[0].start(), reach[0].end())
        if upper:
            return UPPERCLASS, _sentence(text, upper[0].start(), upper[0].end())
        if early:
            return UPPERCLASS, _sentence(text, early[0].start(), early[0].end())
    return "", ""
