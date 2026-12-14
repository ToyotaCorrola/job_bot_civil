"""The civil list, its rows and its tags agree with each other."""
import csv
import json
from pathlib import Path

from dustpan.scraping import board_of

ROOT = Path(__file__).resolve().parent.parent
SECTORS = {"civil_design", "structural", "water_env", "geotech_materials", "transportation", "construction",
           "cm_program_mgmt", "public_agency", "federal", "utility", "developer_owner", "aec_software", "manufacturer"}
TIERS = {"top", "mid", "small"}


def _rows(name):
    with open(ROOT / name, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_every_listed_company_has_a_row_and_a_tag():
    listed = json.loads((ROOT / "lists" / "civil.json").read_text(encoding="utf-8"))["companies"]
    rows = {row["Name"] for row in _rows("companies.csv")}
    tags = {row["Name"] for row in _rows("industries.csv")}
    assert len(listed) == len(set(listed))
    assert [name for name in listed if name not in rows] == []
    assert [name for name in listed if name not in tags] == []


def test_every_row_is_listed_once_and_tagged_with_a_known_sector_and_tier():
    rows = _rows("companies.csv")
    names = [row["Name"] for row in rows]
    assert len(names) == len(set(names))
    tags = {row["Name"]: row for row in _rows("industries.csv")}
    assert [name for name in names if name not in tags] == []
    assert [(name, tag["Sector"]) for name, tag in tags.items() if tag["Sector"] not in SECTORS] == []
    assert [(name, tag["Tier"]) for name, tag in tags.items() if tag["Tier"] not in TIERS] == []


def test_every_row_names_a_reader_that_exists():
    """A misspelt ``@name`` would silently fall back to driving a browser."""
    for row in _rows("companies.csv"):
        assert row["Link"].startswith("http"), row["Name"]
        if row["ClassName"].startswith("@"):
            assert board_of(row["ClassName"]), (row["Name"], row["ClassName"])
