"""Tests for dustpan/relevance.py and the shipped relevance.json."""
import pytest

from dustpan import relevance
from dustpan.models import Posting
from dustpan.relevance import ADJACENT, EXCLUDED, GENERIC, STRONG, classify


@pytest.mark.parametrize("title, sector, discipline", [
    ("Civil Engineering Intern - Summer 2027", "transportation", "civil"),
    ("Structural Engineering Intern", "structural", "structural"),
    ("Water Resources Engineering Co-op", "water_env", "water"),
    ("Geotechnical Intern", "geotech_materials", "geotechnical"),
    ("Environmental Compliance Intern", "water_env", "environmental"),
    ("Transportation Planning Intern", "transportation", "transportation"),
    ("Construction Management Intern - Summer 2027", "transportation", "construction"),
    ("Project Controls Intern", "construction", "construction"),
    ("Field Engineer Intern", "construction", "construction"),
    ("Estimating Intern", "construction", "construction"),
    ("Materials Testing Intern", "geotech_materials", "materials"),
    ("BIM/VDC Intern", "construction", "bim_cad"),
    ("GIS Intern", "water_env", "survey_gis"),
    ("College Aide - Bureau of Water Supply", "public_agency", "water"),
    ("Student Trainee (Civil Engineering)", "federal", "civil"),
    ("⭐️ Civil Engineering Intern", "", "civil"),
    # A title naming several disciplines counts when one of them is in scope.
    ("Mechanical/Electrical/Civil Engineering Intern", "civil_design", "civil"),
    # A role phrase wins over an excluded word beside it.
    ("Finance & Project Controls Intern", "construction", "construction"),
    # Engineering with no discipline, at an engineering employer.
    ("Engineering Intern", "utility", "engineering"),
    ("Student Trainee (Engineering)", "federal", "engineering"),
])
def test_strong(title, sector, discipline):
    verdict = classify(title, sector)
    assert (verdict.label, verdict.discipline) == (STRONG, discipline), verdict.reasons


@pytest.mark.parametrize("title, sector", [
    ("Accounting Intern", "construction"),
    ("Finance Intern", "civil_design"),
    ("Human Resources Intern", "water_env"),
    ("HR Intern", "construction"),
    ("Talent Acquisition Intern", "civil_design"),
    ("Recruiting Intern", "civil_design"),
    ("Marketing Intern", "civil_design"),
    ("Communications Intern", "transportation"),
    ("Legal Intern", "public_agency"),
    ("Sales Intern", "manufacturer"),
    ("Proposal Coordinator Intern", "civil_design"),
    ("Business Development Intern", "construction"),
    ("Executive Assistant Intern", "construction"),
    ("IT Help Desk Intern", "construction"),
    ("IT Intern", "construction"),
    ("Tax Intern", "construction"),
    # Excluded words beat discipline words elsewhere in the title.
    ("Business Operations Intern - Construction Operations", "construction"),
    ("Marketing Intern - Water Group", "water_env"),
    ("Accounting Intern, Transportation", "transportation"),
    # Disciplines nobody asked for.
    ("Electrical Engineering Intern", "utility"),
    ("Architecture Intern - Summer 2027", "transportation"),
    ("Interior Design Intern", "transportation"),
    ("Nursing Student Extern", "public_agency"),
    ("Intern/Co-op - Cyber Security (Spring & Summer 2027)", "geotech_materials"),
    # Trades, not student engineering roles.
    ("Apprentice Electrician", "utility"),
    ("Lineman Apprentice", "utility"),
    ("Summer Laborer", "public_agency"),
    # Software engineering at a software firm, and generic titles outside AEC.
    ("Software Engineer Intern", "aec_software"),
    ("Summer Intern 2027", "aec_software"),
    ("Summer Intern", ""),
    # Vague office functions with no description to rescue them.
    ("Operations Intern", "construction"),
    ("Technology Intern", "construction"),
])
def test_excluded(title, sector):
    verdict = classify(title, sector)
    assert verdict.label == EXCLUDED, verdict.reasons
    assert not verdict.included


@pytest.mark.parametrize("title, sector", [
    ("Summer Intern 2027", "civil_design"),
    ("Intern - Boston", "structural"),
    ("Co-op (Fall 2027)", "construction"),
    ("Student Trainee", "federal"),
    ("College Aide", "public_agency"),
])
def test_generic_only_at_aec_employers(title, sector):
    assert classify(title, sector).label == GENERIC
    assert classify(title, "developer_owner").label == EXCLUDED
    assert classify(title, "").label == EXCLUDED


@pytest.mark.parametrize("title", [
    "Data Analytics Intern", "Power BI Intern - Workforce Analytics", "Python Automation Intern",
    "Urban Planning Intern", "Computational Design Intern",
])
def test_adjacent_only_at_aec_employers(title):
    verdict = classify(title, "public_agency")
    assert (verdict.label, verdict.discipline) == (ADJACENT, "planning" if "Planning" in title else "data_analytics")
    assert classify(title, "aec_software").label == EXCLUDED


class TestDescription:
    CIVIL = "Requirements: currently pursuing a Bachelor's degree in Civil or Environmental Engineering."

    def test_rescues_a_generic_title(self):
        verdict = classify("Summer Intern", "developer_owner", self.CIVIL)
        assert (verdict.label, verdict.discipline) == (STRONG, "civil")

    def test_rescues_a_vague_office_title(self):
        verdict = classify("Operations Intern", "construction",
                           "Students majoring in Construction Management preferred.")
        assert (verdict.label, verdict.discipline) == (STRONG, "construction")

    def test_never_rescues_an_excluded_function(self):
        assert classify("Accounting Intern", "construction", self.CIVIL).label == EXCLUDED
        assert classify("Business Operations Intern - Construction Operations", "construction",
                        self.CIVIL).label == EXCLUDED

    def test_company_boilerplate_is_not_a_degree(self):
        about = ("We are a leading civil engineering and construction firm with offices nationwide. "
                 "The intern will file invoices.")
        assert relevance.described_fields(about) == []
        assert classify("Summer Intern", "developer_owner", about).label == EXCLUDED

    def test_stored_fields_stand_in_for_the_description(self):
        verdict = classify("Summer Intern", "developer_owner", fields=["structural"])
        assert (verdict.label, verdict.discipline) == (STRONG, "structural")

    def test_classify_posting_reads_its_description(self):
        posting = Posting("x:1", "Summer Intern", description=self.CIVIL)
        assert relevance.classify_posting(posting, "developer_owner").label == STRONG


def test_reasons_name_the_keyword():
    assert "Accounting" in classify("Accounting Intern", "construction").reasons[0]
    assert "Project Controls" in classify("Project Controls Intern", "construction").reasons[0]


def test_wildcards_and_case_sensitive_words():
    classifier = relevance.Classifier({
        "generic_sectors": ["x"], "adjacent_sectors": [], "disciplines": {"water": ["hydrolog*"]},
        "excluded": ["audit*"], "excluded_case_sensitive": ["IT"],
    })
    assert classifier.classify("Hydrologic Modeling Intern").label == STRONG
    assert classifier.classify("Internal Auditor Intern", "x").label == EXCLUDED
    assert classifier.classify("IT Intern", "x").label == EXCLUDED
    # The ordinary word "it" is not the department.
    assert classifier.classify("Make it Happen Intern", "x").label == GENERIC


def test_cli(capsys):
    assert relevance.main(["Project Controls Intern", "--sector", "construction"]) == 0
    out = capsys.readouterr().out
    assert "strong" in out and "construction" in out


def test_load_sectors(tmp_path):
    path = tmp_path / "industries.csv"
    path.write_text("Name,Sector,Tier,Segment\nAcme,construction,mid,general\n", encoding="utf-8")
    assert relevance.load_sectors(path) == {"Acme": "construction"}
    assert relevance.load_sectors(tmp_path / "missing.csv") == {}


# The first part of a title that says anything decides: the job before the team.
@pytest.mark.parametrize("title, label, discipline", [
    ("Electrical Engineering Intern - Aviation & Federal (Morristown)", "excluded", ""),
    ("Mechanical Engineering Intern- Land Development", "excluded", ""),
    ("Electrical Engineering Intern (Aviation) - Summer 2027", "excluded", ""),
    ("Process Mechanical Engineering Intern - Water (Summer 2027)", "excluded", ""),
    ("Architecture Intern - Aviation & Federal", "excluded", ""),
    ("Electrical Design Intern - Industrial & Water Engineering (Summer 2027)", "excluded", ""),
    ("Intern - Mechanical Engineering (Water)", "excluded", ""),
    ("Structural Engineering Intern - Global Facilities, Food & Beverage (Wallingford)", "strong", "structural"),
    ("Traffic/Electrical and Highways Intern", "strong", "transportation"),
    ("Mechanical/Electrical/Plumbing/Structural Engineering Interns", "strong", "structural"),
    ("Summer 2027 Internships- Structural, Mechanical, Electrical", "strong", "structural"),
    ("Engineering Intern - Summer 2027 - Water", "strong", "water"),
    ("Water Business Group Intern", "strong", "water"),
    ("Student Intern Program, Summer 2027 - Engineering, Architecture, Landscape Architecture", "strong", "engineering"),
])
def test_the_job_named_first_decides(title, label, discipline):
    verdict = classify(title, "civil_design")
    assert (verdict.label, verdict.discipline) == (label, discipline), verdict.reasons


@pytest.mark.parametrize("title", [
    "Law Student Intern (Unpaid)", "Law School Summer (1L) Intern 2027", "Leasing Summer 2027 Internship - New York, NY",
    "ICT Security Intern", "Electronic Security Intern", "Science Communication Intern",
    "DOD SkillBridge Intern - Superintendent, Project Engineer",
    "WED - Intern Civil Engineer (Summer 2027) (For Current & Recent HNTB Interns Only)",
    "Returning New Grad Software Engineer I (For Current/Previous Interns ONLY)",
])
def test_more_functions_outside_the_field(title):
    assert classify(title, "public_agency").label == "excluded"


@pytest.mark.parametrize("title, sector, label, discipline", [
    ("Internship Program - Bay Area, CA - 2026 - 2027", "construction", "generic", ""),
    ("Summer 2027 Intern - General Applicant Pool", "civil_design", "generic", ""),
    ("General Internship Application", "civil_design", "generic", ""),
    ("Student Assistant (Statewide)", "public_agency", "generic", ""),
    ("Student Assistant (Region 3 Fleet Administration)", "public_agency", "excluded", ""),
    ("Field Services Intern", "water_env", "generic", ""),
    ("Summer Internship & Co-Op Program - Materials", "geotech_materials", "strong", "materials"),
    ("Waste Management Intern - Summer 2027", "water_env", "strong", "environmental"),
    ("WPP Nonpoint Source Management Section Intern (Unpaid)", "public_agency", "strong", "environmental"),
    ("Union Summer Intern: Civil/Structural Drafting Technician", "utility", "strong", "structural"),
    ("Union - Apprentice Concrete", "construction", "excluded", ""),
    ("IRATA Apprentice & Journeyperson Pipefitter", "construction", "excluded", ""),
    ("Materials Management Intern", "utility", "excluded", ""),
    ("College Aide - Program Reporting and Evaluation", "public_agency", "excluded", ""),
])
def test_what_a_student_job_is_called_does_not_decide(title, sector, label, discipline):
    verdict = classify(title, sector)
    assert (verdict.label, verdict.discipline) == (label, discipline), verdict.reasons


# Agencies and utilities hire across every function, so a title that names one the lists do not know is not kept.
@pytest.mark.parametrize("title, label", [
    ("College Aide", "generic"),
    ("College Aide (Summer 2027)", "generic"),
    ("Summer Aide / Intern", "generic"),
    ("Student Intern, Level II", "generic"),
    ("CAREER DEVELOPMENT INTERN (VARIOUS SPECIALTIES)", "generic"),
    ("Student Assistant (Statewide)", "generic"),
    ("Technical Services Intern", "generic"),
    ("Student Intern, Level III", "generic"),
    ("Public Service Aide - Associate to Professionals - SFPUC Internship, 2026 (9922)", "generic"),
    ("Canals Public Engagement Intern", "excluded"),
    ("Environmental Planning/Public Involvement Intern - Summer 2027", "strong"),
    ("Revenue Intern (UNPAID)", "excluded"),
    ("Summer Intern, Labor Relations", "excluded"),
    ("Summer Intern, Continuous Improvement", "excluded"),
    ("College Aide, Bureau of Immunization", "excluded"),
    ("Summer Intern - Wind Development", "excluded"),
    ("Consumer Examination Unit Summer Intern", "excluded"),
    ("Policy and Analysis Intern", "excluded"),
    ("Summer Intern, Civil Engineering", "strong"),
    ("Engineering Aide Temp Coops - College Students (Engineering Majors)", "strong"),
])
def test_agencies_keep_only_bare_student_titles_as_generic(title, label):
    assert classify(title, "public_agency").label == label, classify(title, "public_agency").reasons


@pytest.mark.parametrize("title", ["Diagnostics Intern", "Campus Intern - Portland", "Summer Intern - City Design"])
def test_engineering_firms_keep_unknown_functions_as_generic(title):
    assert classify(title, "structural").label == "generic"


@pytest.mark.parametrize("title", [
    "Power Delivery Intern (Summer 2027)", "2027 Summer Power Intern", "Control Systems Intern (Summer 2027)",
    "Missile Guidance & Control Systems Intern (Summer 2027)", "Hydrometallurgy Process Intern", "Piping Design Intern",
    "Apprentice Drywaller", "HRIS Intern", "Venture Capital Investment Intern - Summer 2027",
    "RCRA Intern (University at Buffalo Students ONLY)", "Solar Technician Apprentice", "Deputy Sheriff Cadet - Unclassified",
])
def test_more_titles_outside_the_field_at_engineering_firms(title):
    assert classify(title, "civil_design").label == "excluded"


@pytest.mark.parametrize("title, discipline", [
    ("EH&S Summer 2027 Intern", "construction"), ("Hydrogeology Intern", "water"), ("Geophysics Intern", "geotechnical"),
    ("Laboratory Intern", "materials"), ("Ecosystem Restoration Intern (Gainesville, VA)", "environmental"),
    ("Power BI Intern", "data_analytics"),
])
def test_more_disciplines(title, discipline):
    verdict = classify(title, "civil_design")
    assert verdict.included and verdict.discipline == discipline, verdict.reasons


@pytest.mark.parametrize("title, badge", [
    ("Planning Intern (Summer 2027)", "planning"), ("Urban Design & Planning Intern", "planning"),
    ("Clean Energy Engineering Intern (Summer 2027)", "energy"), ("Data Science Intern", "data_analytics"),
])
def test_adjacent_work_is_badged_by_what_it_is(title, badge):
    verdict = classify(title, "civil_design")
    assert (verdict.label, verdict.discipline) == ("adjacent", badge), verdict.reasons


@pytest.mark.parametrize("title, discipline", [
    ("Environmental Scientist/Geologist Intern", "environmental"), ("Field Engineer Intern, Geotechnical", "geotechnical"),
    ("Civil Engineering Intern, Water Resources", "water"), ("Structural Engineer Intern, Water", "structural"),
])
def test_a_role_that_names_its_field_keeps_it(title, discipline):
    assert classify(title, "civil_design").discipline == discipline
