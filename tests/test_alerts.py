"""Tests for dustpan/alerts.py: which new postings an alert shows, and how."""
from datetime import date

import pytest

from dustpan import alerts
from dustpan.alerts import HIDDEN_STANDING, NOT_INTERNSHIP, OFF_FIELD, OFF_MAP, PAST_SEASON, past_season, select
from dustpan.models import Company

TODAY = date(2026, 12, 13)
SETTINGS = {"policy": {"tiers": [1, 2, 3], "allow_remote": True, "allow_unknown": True, "drop_out_of_scope": True},
            "hide_upperclass_only": False}
SECTORS = {"Acme Engineers": "civil_design", "BuildCo": "construction", "SoftCo": "aec_software"}


def message(**companies):
    return {"companies": {name.replace("_", " "): {"jobs": jobs, "link": f"https://example.com/{name}"}
                          for name, jobs in companies.items()}}


def job(title, location="New York, NY", **extra):
    return {"title": title, "date": "2026-12-13", "location": location, **extra}


def pick(msg, **settings):
    return select(msg, SECTORS, {**SETTINGS, **settings}, TODAY)


class TestPastSeason:
    @pytest.mark.parametrize("title, season", [
        ("Civil Intern - Summer 2026", "Summer 2026"),
        ("Fall 2026 Co-op", "Fall 2026"),
        ("2025 Summer Intern", "Summer 2025"),
        ("Summer Intern (June 2026 - August 2026)", "Summer 2026"),
        ("2025 Intern", "2025"),
    ])
    def test_past(self, title, season):
        assert past_season(title, TODAY) == season

    @pytest.mark.parametrize("title", [
        "Spring 2027 Co-op", "Summer 2027 Intern", "Fall 2027 Co-op", "Summer 2028 Intern", "Civil Engineering Intern",
        "Fall 2026 / Spring 2027 Co-op", "Intern/Co-op (Spring & Summer 2027)", "2026-2027 Academic Year Intern",
        "2026 Intern",
    ])
    def test_still_ahead_or_undated(self, title):
        assert past_season(title, TODAY) == ""

    def test_a_season_is_past_once_it_has_begun(self):
        assert past_season("Summer 2027 Intern", date(2027, 6, 30)) == ""
        assert past_season("Summer 2027 Intern", date(2027, 7, 1)) == "Summer 2027"


class TestSelect:
    def test_keeps_an_in_field_internship(self):
        picked = pick(message(Acme_Engineers=[job("Civil Engineering Intern - Summer 2027")]))
        assert [a.title for a in picked.alerts] == ["Civil Engineering Intern - Summer 2027"]
        assert picked.alerts[0].place.tier == 1 and picked.alerts[0].relevance.discipline == "civil"

    def test_each_filter_names_its_reason(self):
        picked = pick(message(Acme_Engineers=[
            job("Senior Civil Engineer"),
            job("Civil Engineering Intern - Summer 2026"),
            job("Accounting Intern"),
            job("Marketing Intern - Summer 2027"),
            job("Structural Engineering Intern", "Billings, MT"),
            job("Geotechnical Intern", "London, United Kingdom"),
        ]))
        assert not picked
        assert picked.counts == {NOT_INTERNSHIP: 1, PAST_SEASON: 1, OFF_FIELD: 2, OFF_MAP: 2}

    def test_generic_title_needs_an_aec_employer(self):
        picked = pick(message(Acme_Engineers=[job("Summer Intern 2027")], SoftCo=[job("Summer Intern 2027")]))
        assert [a.company for a in picked.alerts] == ["Acme Engineers"]
        assert alerts.badges(picked.alerts[0]) == [("discipline not stated", "muted")]

    def test_stored_degree_fields_rescue_a_title(self):
        picked = pick(message(SoftCo=[job("Summer Intern 2027", fields="civil|construction")]))
        assert picked.alerts[0].relevance.discipline == "civil"

    def test_remote_and_unknown_follow_the_policy(self):
        msg = message(Acme_Engineers=[job("Civil Intern", "Remote"), job("Water Resources Intern", "Multiple Locations")])
        assert len(pick(msg).alerts) == 2
        narrowed = pick(msg, policy={**SETTINGS["policy"], "allow_remote": False, "allow_unknown": False})
        assert not narrowed and narrowed.counts == {OFF_MAP: 2}

    def test_tiers_follow_the_policy(self):
        msg = message(Acme_Engineers=[job("Civil Intern", "Chicago, IL"), job("Civil Co-op", "Newark, NJ")])
        picked = pick(msg, policy={**SETTINGS["policy"], "tiers": [1]})
        assert [a.title for a in picked.alerts] == ["Civil Co-op"]

    def test_upperclass_only_is_kept_apart(self):
        msg = message(Acme_Engineers=[
            job("Civil Engineering Intern", standing="upperclass", standing_line="Rising juniors and seniors only."),
            job("Water Resources Intern", standing="underclass", standing_line="Open to all class years."),
            job("Rising Senior Structural Internship"),
        ])
        picked = pick(msg)
        assert [a.title for a in picked.main] == ["Water Resources Intern"]
        assert {a.title for a in picked.upperclass} == {"Civil Engineering Intern", "Rising Senior Structural Internship"}
        hidden = pick(msg, hide_upperclass_only=True)
        assert [a.title for a in hidden.alerts] == ["Water Resources Intern"]
        assert hidden.counts == {HIDDEN_STANDING: 2}

    def test_summary_counts_new_york_and_new_jersey(self):
        picked = pick(message(
            Acme_Engineers=[job("Civil Intern"), job("Civil Co-op", "Parsippany, NJ"), job("Survey Intern", "Boston, MA")],
            BuildCo=[job("Project Engineer Intern", "Chicago, IL")]))
        assert picked.summary() == "4 new postings from 2 companies, 2 in New York/NJ"
        one = pick(message(BuildCo=[job("Project Engineer Intern", "Chicago, IL")]))
        assert one.summary() == "1 new posting from 1 company, 0 in New York/NJ"

    def test_settings_come_from_config(self):
        assert alerts.load_settings({"hide_upperclass_only": True, "LOCATION_POLICY": {"tiers": [1]}}) == {
            "policy": {"tiers": [1], "allow_remote": True, "allow_unknown": True, "drop_out_of_scope": True},
            "hide_upperclass_only": True}
        assert alerts.load_settings({})["hide_upperclass_only"] is False


class TestRender:
    MSG = message(
        Acme_Engineers=[
            job("Civil Engineering Intern - Summer 2027", "Albany, NY; New York, NY", url="https://example.com/j/1?a=1&b=2"),
            job("Structural Intern", "Chicago, IL", standing="underclass", standing_line="Open to all class years."),
            job("Summer Intern 2027", "Remote"),
            job("Data Analytics Intern", ""),
            job("Geotechnical Intern", "Boston, MA", standing="upperclass", standing_line="Junior standing required."),
            job("Accounting Intern"),
        ],
        BuildCo=[job("Project Controls Intern", "Newark, NJ"), job("Field Engineer Intern", "Billings, MT")],
        Zeta_Builders=[job("Civil Engineering Intern", "Boston, MA")],
    )

    @pytest.fixture()
    def body(self):
        sectors = {**SECTORS, "Zeta Builders": "construction"}
        return alerts.render(select(self.MSG, sectors, SETTINGS, TODAY), icons={})

    def test_heading_and_summary(self, body):
        assert alerts.branding.INTERNSHIP_HEADING in body
        assert "7 new postings from 3 companies, 2 in New York/NJ" in body

    def test_sections_run_tier_by_tier_then_upperclass(self, body):
        order = [body.index(alerts.TIER_HEADINGS[1]), body.index(alerts.TIER_HEADINGS[2]),
                 body.index(alerts.TIER_HEADINGS[9]), body.index(alerts.UPPERCLASS_HEADING)]
        assert order == sorted(order)
        assert alerts.TIER_HEADINGS[3] not in body

    def test_new_york_and_new_jersey_companies_lead_their_tier(self, body):
        tier1 = body[body.index(alerts.TIER_HEADINGS[1]):body.index(alerts.TIER_HEADINGS[2])]
        assert tier1.index("Acme Engineers") < tier1.index("BuildCo") < tier1.index("Zeta Builders")

    def test_shows_the_in_scope_place(self, body):
        assert "· New York, NY + other locations</span>" in body

    def test_badges(self, body):
        assert ">civil</span>" in body and ">structural</span>" in body and ">construction</span>" in body
        assert ">Open to underclassmen</span>" in body and ">Needs junior/senior</span>" in body
        assert ">discipline not stated</span>" in body and ">adjacent</span>" in body

    def test_upperclass_section_holds_only_those(self, body):
        lower = body[body.index(alerts.UPPERCLASS_HEADING):]
        assert "Geotechnical Intern" in lower and "Junior standing required." in lower
        assert "Project Controls Intern" not in lower
        assert "Geotechnical Intern" not in body[:body.index(alerts.UPPERCLASS_HEADING)]

    def test_filtered_postings_never_appear(self, body):
        assert "Accounting Intern" not in body and "Field Engineer Intern" not in body

    def test_links(self, body):
        assert '<a href="https://example.com/j/1?a=1&amp;b=2"' in body
        assert body.count("Apply Here") == 6  # one per company in each section it appears in
        assert 'href="https://example.com/BuildCo"' in body

    def test_escapes_what_boards_send(self):
        msg = message(Acme_Engineers=[job("Civil <b>Engineering</b> Intern", "R&D <Campus>")])
        body = alerts.render(select(msg, SECTORS, SETTINGS, TODAY), icons={})
        assert "Civil &lt;b&gt;Engineering&lt;/b&gt; Intern" in body and "<b>Engineering" not in body
        assert "R&amp;D &lt;Campus&gt;" in body


def test_scrape_report():
    data = {"companies": {
        "Acme Engineers": [job("Civil Engineering Intern"), job("Accounting Intern"), job("Civil Engineer"),
                           {**job("Old Intern"), "closed": "2026-12-01"}],
        "BuildCo": []},
        "failing": {"BuildCo": {"since": "2026-12-13", "error": "HTTPError: 404"}}}
    companies = [Company("Acme Engineers", "https://a", "@greenhouse"), Company("BuildCo", "https://b", "@icims")]
    report = alerts.scrape_report(data, companies, SECTORS, SETTINGS, TODAY)
    assert "2 companies scraped: 3 open postings read, 2 of them internships, 1 that an alert would show." in report
    assert "| Acme Engineers | civil_design | 3 | 2 | 0 | 1 | 0 | 1 | 0 |  | Civil Engineering Intern |" in report
    assert "HTTPError: 404" in report
    # Failing companies are listed first.
    assert report.index("| BuildCo") < report.index("| Acme Engineers")


def test_decisions_say_what_happened_to_each_internship_and_why():
    data = {"companies": {"Acme Engineers": [
        job("Civil Engineering Intern"), job("Accounting Intern"), job("Civil Engineer"),
        job("Water Resources Intern", location="Elko, NV")]}}
    companies = [Company("Acme Engineers", "https://a", "@greenhouse")]
    rows = {row[1]: row for row in alerts.decisions(data, companies, SECTORS, SETTINGS, TODAY)}
    assert set(rows) == {"Civil Engineering Intern", "Accounting Intern", "Water Resources Intern"}
    assert len(alerts.DECISION_COLUMNS) == len(rows["Civil Engineering Intern"])
    assert rows["Civil Engineering Intern"][3] == "kept" and rows["Civil Engineering Intern"][4] == "strong"
    assert rows["Accounting Intern"][3] == "dropped: outside the field" and rows["Accounting Intern"][9]
    assert rows["Water Resources Intern"][2:4] == ("Elko, NV", "dropped: location out of scope")


def test_decisions_give_each_posting_its_own_place_when_titles_repeat():
    data = {"companies": {"Acme Engineers": [
        job("Civil Engineering Intern", location="Elko, NV"), job("Civil Engineering Intern", location="New York, NY"),
        job("Civil Engineering Intern", location="Minot, ND")]}}
    companies = [Company("Acme Engineers", "https://a", "@greenhouse")]
    rows = alerts.decisions(data, companies, SECTORS, SETTINGS, TODAY)
    assert sorted((row[2], row[3]) for row in rows) == [
        ("Elko, NV", "dropped: location out of scope"), ("Minot, ND", "dropped: location out of scope"),
        ("New York, NY", "kept")]
