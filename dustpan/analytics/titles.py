"""Step 3: pull structured fields out of a job title.

The scraper stores nothing but a title string, so season, target year, level,
degree and domain all have to be read back out of the text. Every rule here is a
regex over the lowercased title; the domain rules are ordered and the first match
wins, which is how "Construction Materials Testing Intern" lands in ``materials``
rather than ``construction``.

The internship test is stricter than :func:`dustpan.utils.is_internship`, which the
email alerts use: that one matches the bare substring ``"ship"`` and so also fires
on "Leadership", "Ownership" and "Shipping". Word boundaries are used here instead,
because a false positive that is harmless in an email digest would skew a chart.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

# ── Seasons ───────────────────────────────────────────────────────────────────

_SEASON_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("summer", re.compile(r"\bsummer\b")),
    ("fall", re.compile(r"\b(?:fall|autumn)\b")),
    ("winter", re.compile(r"\bwinter\b")),
    ("spring", re.compile(r"\bspring\b")),
]

# ── Target year ───────────────────────────────────────────────────────────────

_YEAR_RE = re.compile(r"\b(20[2-3]\d)\b")

# ── Internship / level ────────────────────────────────────────────────────────

_INTERNSHIP_RE = re.compile(
    r"\bintern(?:s|ship|ships)?\b"
    r"|\bco-?ops?\b|\bco op\b"
    r"|\bapprentice(?:ship)?s?\b"
    r"|\btrainees?\b"
    r"|\bexternship\b"
    r"|\bpracticum\b"
    r"|\bsummer analyst\b"
    r"|\bstudent (?:researcher|worker|associate|assistant)\b"
    r"|\b(?:industrial )?placement student\b"
)

_NEW_GRAD_RE = re.compile(
    r"\bnew ?grad(?:uate)?s?\b"
    r"|\b(?:university|college|recent|phd) grad(?:uate)?s?\b"
    r"|\bgrad(?:uate)? (?:program|hire|rotational|scheme)\b"
    r"|\bearly[- ]career\b"
    r"|\bentry[- ]level\b"
    r"|\bcampus hire\b"
    r"|\brotational program\b"
    r"|\bresidency\b"
    r"|\bassociate program\b"
    r"|\bjunior\b"
    r"|\bclass of 20\d\d\b"
    r"|\b20\d\d (?:start|grad(?:uate)?s?)\b"
)

# An engineering role, for the site's new-grad view: the title names an engineer
# (or one of construction's entry roles: estimator, superintendent, assistant
# project manager), or a civil, environmental or construction subject ("Civil
# Designer", "Hydrologist", "Transportation Planner"), and isn't a sales,
# support, office or trades role that borrows the words ("Sales Engineer",
# "Water Treatment Operator", "Construction Accountant").
_ENGINEERING_ROLE_RE = re.compile(
    r"\bengineer(?:s|ing)?\b|\beit\b|\be\.i\.t\b"
    r"|\bestimators?\b|\bsuperintendents?\b|\bassistant project managers?\b"
)
_CIVIL_TOPIC_RE = re.compile(
    r"\bcivil\b|\bstructur(?:al|es?)\b|\bbridges?\b|\bseismic\b"
    r"|\bgeotech\w*|\bgeolog\w*|\bhydrogeolog\w*|\btunnel(?:s|ing)?\b"
    r"|\bwater\b|\bwastewater\b|\bstormwater\b|\bhydrolog\w*|\bhydraulics?\b|\bcoastal\b"
    r"|\benvironmental\b|\bremediation\b|\bair quality\b|\bwetlands?\b"
    r"|\btransportation\b|\btraffic\b|\btransit\b|\bhighways?\b|\broadways?\b|\brail(?:road|way)?\b"
    r"|\bairports?\b|\baviation\b|\bpavements?\b"
    r"|\bconstruction\b|\bpre-?construction\b|\bland development\b|\bsite development\b"
    r"|\bmaterials testing\b|\bsurvey(?:ors?|ing)?\b|\bgis\b|\bgeospatial\b|\bbim\b|\bvdc\b"
)
# An engineer of another field ("Software Engineer", "Electrical Engineer I"):
# engineering, but not this site's, unless the title names a civil subject too
# ("Mechanical Engineer, Water Treatment").
_OTHER_FIELD_RE = re.compile(
    r"\bsoftware\b|\bfirmware\b|\bhardware\b|\bfull[- ]?stack\b|\bfront[- ]?end\b|\bback[- ]?end\b|\bdevops\b"
    r"|\bcloud\b|\bnetwork\b|\bsecurity\b|\bdata\b|\bmachine learning\b|\bml\b|\bai\b|\bit\b"
    r"|\belectrical\b|\belectronics?\b|\bmechanical\b|\bchemical\b|\baerospace\b|\bbiomedical\b|\bnuclear\b"
    r"|\bindustrial\b|\bmanufacturing\b|\bsystems\b|\bcontrols\b|\bprocess\b|\bpetroleum\b|\bmining\b"
)
_NOT_ENGINEERING_ROLE_RE = re.compile(
    r"\b(?:sales|pre-?sales|solutions?|customer|support|recruit(?:er|ers|ing)?|technicians?"
    # The assistant project manager is construction's entry role; other managers are not.
    r"|(?<!assistant project )managers?"
    r"|coordinators?|directors?|operators?|drivers?|laborers?|clerks?|administrat\w*|accountants?|accounting"
    r"|marketing|attorneys?|counsel|paralegals?|trainers?|tutors?|strateg\w*)\b"
)
# Roles a subject alone doesn't make engineering ("Construction Associate",
# "Environmental Assistant II"); the word as a rank ("Associate Environmental
# Scientist") is fine, and "Associate Engineer" still counts by naming an engineer.
_TOPIC_ONLY_NOT_RE = re.compile(
    r"\b(?:associates?|assistants?|interns?)(?:\s+(?:i{1,3}|iv|v|\d))?\s*(?:$|[,(/|:–-])"
)

# ── Degree ────────────────────────────────────────────────────────────────────

_DEGREE_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("phd", re.compile(r"\bph\.? ?d\.?\b|\bdoctoral\b|\bdoctorate\b")),
    ("masters", re.compile(r"\bm\.? ?s\.?\b|\bmaster'?s\b|\bmba\b|\bm\.? ?eng\b")),
    ("bachelors", re.compile(r"\bb\.? ?s\.?\b|\bbachelor'?s?\b|\bundergrad(?:uate)?\b")),
]

# Ranked most advanced first, so DEGREE_ORDER[0] wins when a title lists several
# ("Student Researcher, BS/MS" keeps both in `degrees` but reports "masters").
DEGREE_ORDER = ("phd", "masters", "bachelors")

# ── Domain ────────────────────────────────────────────────────────────────────

# Ordered: the first pattern that matches decides the domain. The order runs from
# the most specific claim to the broadest:
#
# 1. A tool or method (BIM/CAD, survey/GIS, data) outranks the discipline it is
#    used in: "Structural BIM Intern" is a modelling job, "Transportation Data
#    Analyst" an analytics one.
# 2. ``materials`` comes before every discipline because its titles borrow their
#    words ("Construction Materials Testing", "Geotechnical & Materials Lab").
# 3. ``structural`` comes before ``transportation``: "Bridge Engineering Intern"
#    is structural (bridges are designed by structural engineers, and
#    ``relevance.json`` badges them the same way), as is "Transportation
#    Structures Intern".
# 4. ``construction`` is last: its words ("construction", "project engineer",
#    "inspector") sit in many titles that name a discipline too ("Bridge
#    Construction Inspector", "Water Project Engineer").
_DOMAIN_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("bim_cad", re.compile(
        r"\bbim\b|\bvdc\b|\bcadd?\b|\bautocad\b|\brevit\b|\bcivil ?3d\b|\bmicrostation\b"
        r"|\bdraft(?:er|ers|ing|sperson)\b|\bvirtual design\b|\bdesign technolog\w*"
        r"|\b3d model\w*|\bdigital (?:delivery|engineering|twins?)\b"
    )),
    ("survey_gis", re.compile(
        r"\bsurvey(?:s|ors?|ing)?\b|\bgis\b|\bgeospatial\b|\bgeomatics\b|\bphotogrammetr\w*"
        r"|\blidar\b|\bmapping\b|\bremote sensing\b|\bcartograph\w*"
    )),
    ("data_analytics", re.compile(
        r"\bdata (?:analy|scien|engineer|visuali[sz]|manage)\w*|\banalytics\b|\bpower ?bi\b|\btableau\b"
        r"|\bbusiness intelligence\b|\bstatistic(?:s|ian|al)\b|\bmachine learning\b|\bpython\b|\bsql\b"
    )),
    ("materials", re.compile(
        r"\bmaterials? (?:testing|engineer\w*|technicians?|lab\w*|science|scientist|inspect\w*)"
        r"|\bmaterials\b|\bcmt\b|\basphalt\b|\baggregates?\b|\bconcrete (?:testing|lab\w*|technicians?|technolog\w*)"
        r"|\bspecial inspect\w*|\bnon-?destructive\b|\bndt\b|\bmetallurg\w*"
    )),
    ("structural", re.compile(
        r"\bstructur(?:al|es?)\b|\bbridges?\b|\bseismic\b|\bfacades?\b"
        r"|\bbuilding (?:enclosures?|envelope|technology)\b|\bforensic\w*"
    )),
    ("geotechnical", re.compile(
        r"\bgeotech\w*|\bgeo-technical\b|\bgeostructural\b|\bgeolog\w*|\bhydrogeolog\w*|\bsoils?\b"
        r"|\bfoundations?\b|\btunnel(?:s|ing)?\b|\bearthwork\w*|\bsubsurface\b"
    )),
    ("water_env", re.compile(
        r"\bwater\b|\bwastewater\b|\bstormwater\b|\bhydrolog\w*|\bhydraulics?\b|\bcoastal\b|\bflood\w*"
        r"|\bwatersheds?\b|\bdrainage\b|\bsewer\w*|\bdams?\b|\blevees?\b|\bdredg\w*"
        # "Environmental Health & Safety" is a site-safety job: construction's.
        r"|\benvironment(?:al)?\b(?!,? (?:health|safety))|\bremediation\b|\bair quality\b|\becolog\w*"
        r"|\bwetlands?\b|\bsustainab\w*|\bclimate\b|\bresilien\w*|\bnatural resources\b|\bsolid waste\b"
    )),
    ("transportation", re.compile(
        r"\btransportation\b|\btraffic\b|\btransit\b|\bhighways?\b|\broadways?\b|\broads?\b|\bstreets?\b"
        r"|\brail(?:road|roads|way|ways)?\b|\baviation\b|\bairports?\b|\bairfields?\b|\bpavements?\b"
        r"|\bmobility\b|\bports?\b"
    )),
    ("construction", re.compile(
        r"\bconstruction\b|\bpre-?construction\b|\b(?:project|field|site|office|resident|cost) engineer\w*"
        r"|\bestimat(?:e|es|or|ors|ing)\b|\bsuperintendents?\b|\bproject (?:manage\w*|controls?)\b"
        r"|\bschedul(?:er|ers|ing)\b|\bsafety\b|\behs\b|\bquality (?:control|assurance)\b|\bqa/?qc\b"
        r"|\binspect(?:or|ors|ion|ions)\b|\bcommissioning\b|\bowner'?s rep\w*|\bcontractors?\b|\bbuilders?\b"
    )),
]

# A title with none of these reads as page furniture rather than a job (nav labels,
# blog headlines, location filters) and is flagged rather than silently classified.
_ROLE_WORD_RE = re.compile(
    r"engineer|intern|analyst|scientist|develop|design|research|manager|associate"
    r"|specialist|technician|coordinator|architect|consultant|program|co-?op"
    r"|apprentic|trainee|fellow|graduate|technolog|software|hardware|data|product"
    r"|quant|security|marketing|finance|account|sales|operation|business|legal"
    r"|human resource|recruit|support|admin|advisor|strateg|writer|editor|artist"
    r"|animator|counsel|nurse|therap|teach|instructor|professor|attorney|audit"
    r"|tax|actuar|underwrit|pilot|mechanic|electric|civil|chemical|biolog|physic"
    r"|math|statistic|assistant|lead\b|director|officer|clerk|buyer|planner"
    r"|survey|drafter|inspector|estimat|superintend|foreman|laborer|scheduler|modeler|geolog|hydrolog"
)


@dataclass(frozen=True)
class ParsedTitle:
    """Structured fields read out of a job title.

    Attributes:
        season: First season named in the title, or None.
        seasons: Every season named, in the order they appear, pipe-joined.
        target_year: First 20xx year in the title, or None.
        is_internship: Whether the title names an internship, co-op or equivalent.
        level: ``"intern"``, ``"new_grad"`` or ``"unspecified"``.
        degree: Most advanced degree named, or None.
        degrees: Every degree named, pipe-joined in :data:`DEGREE_ORDER` order.
        domain: First matching entry in the ordered domain table, else ``"other"``.
        has_role_word: False when the text contains no job vocabulary at all,
            which usually means the scraper picked up page furniture.
    """

    season: Optional[str]
    seasons: str
    target_year: Optional[int]
    is_internship: bool
    level: str
    degree: Optional[str]
    degrees: str
    domain: str
    has_role_word: bool

    def as_dict(self) -> Dict[str, object]:
        """Return the fields as a plain dict, ready to become dataframe columns."""
        return asdict(self)


def _find_seasons(text: str) -> List[str]:
    """Return the seasons named in *text*, ordered by where they appear."""
    hits = []
    for name, pattern in _SEASON_PATTERNS:
        match = pattern.search(text)
        if match:
            hits.append((match.start(), name))
    return [name for _, name in sorted(hits)]


def _find_degrees(text: str) -> List[str]:
    """Return the degrees named in *text*, most advanced first."""
    found = {name for name, pattern in _DEGREE_PATTERNS if pattern.search(text)}
    return [name for name in DEGREE_ORDER if name in found]


def _find_domain(text: str) -> str:
    """Return the first matching domain, or ``"other"``."""
    for name, pattern in _DOMAIN_PATTERNS:
        if pattern.search(text):
            return name
    return "other"


def is_internship(title: str) -> bool:
    """Return True if *title* names an internship, co-op or equivalent.

    Stricter than :func:`dustpan.utils.is_internship`: this one respects word
    boundaries, so "Leadership Program" and "Shipping Analyst" do not match.
    """
    return bool(_INTERNSHIP_RE.search(title.lower()))


# A title that names a level above new grad: "Senior", "Lead", "Engineer II". Not
# "Staff": at civil and environmental firms "Staff Engineer" is the entry-level title.
_SENIOR_RE = re.compile(
    r"\b(?:senior|sr\.?|principal|lead|manager|director|head|vp|architect|chief|expert|distinguished"
    r"|ii|iii|iv|v|2|3|4|5)\b"
)


def is_senior_title(title: str) -> bool:
    """Return True if *title* names a level above new grad (senior, lead, II and up)."""
    return bool(_SENIOR_RE.search(title.lower()))


def is_engineering_role(title: str) -> bool:
    """Return True if *title* is a civil, environmental or construction engineering job.

    Narrower than the domain table: "Construction Accountant" and "Water
    Treatment Operator" are not engineering roles even though their domains are
    construction and water. An engineer of another field ("Software Engineer")
    counts only when the title names a civil subject too.
    """
    text = title.lower()
    if _NOT_ENGINEERING_ROLE_RE.search(text):
        return False
    topic = bool(_CIVIL_TOPIC_RE.search(text))
    if _ENGINEERING_ROLE_RE.search(text):
        return topic or not _OTHER_FIELD_RE.search(text)
    return topic and not _TOPIC_ONLY_NOT_RE.search(text)


def parse_title(title: str) -> ParsedTitle:
    """Read season, target year, level, degree and domain out of a job title.

    Args:
        title: Raw title string as scraped.

    Returns:
        A :class:`ParsedTitle` with whatever the text supports; fields the title
        does not mention come back as None or ``"unspecified"``.
    """
    text = title.lower()

    seasons = _find_seasons(text)
    degrees = _find_degrees(text)
    year_match = _YEAR_RE.search(text)
    intern = bool(_INTERNSHIP_RE.search(text))

    if intern:
        level = "intern"
    elif _NEW_GRAD_RE.search(text):
        level = "new_grad"
    else:
        level = "unspecified"

    return ParsedTitle(
        season=seasons[0] if seasons else None,
        seasons="|".join(seasons),
        target_year=int(year_match.group(1)) if year_match else None,
        is_internship=intern,
        level=level,
        degree=degrees[0] if degrees else None,
        degrees="|".join(degrees),
        domain=_find_domain(text),
        has_role_word=bool(_ROLE_WORD_RE.search(text)),
    )
