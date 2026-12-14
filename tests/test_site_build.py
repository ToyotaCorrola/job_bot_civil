"""Tests for dustpan/site/build.py."""
import json
import re
from datetime import date, datetime

import pytest

from dustpan import branding, location_filter, relevance
from dustpan.alerts import Alert, badges
from dustpan.models import Company
from dustpan.site.build import (NO_ALERT_FIELDS, OTHER_FIELDS, TEMPLATE, alert_fields, build_payload, discipline_label,
                              internship_rows, new_grad_rows, other_jobs, other_rows, render)
from dustpan.site.forecast import SOON, Forecast, Opening

TODAY = date(2026, 11, 1)


class TestInternshipRows:
    def test_keeps_starred_titles_open_or_closed_lately(self):
        entries = [
            {"title": "⭐️ Structural Engineering Intern, MS - Summer 2027", "date": "2026-10-20", "id": "x:1",
             "url": "https://jobs.example/1", "location": "Boston, MA"},
            {"title": "Senior Structural Engineer", "date": "2026-10-20"},
            {"title": "⭐️ Geotechnical Co-op", "date": "N/A", "closed": "2026-10-25"},
            {"title": "⭐️ Old Civil Intern", "date": "2026-09-30", "closed": "2026-09-01"},
            {"title": "⭐️ Backlog Civil Intern", "date": "N/A", "closed": "N/A"},
            "⭐️ Legacy string",
        ]
        rows = internship_rows("Acme", entries, TODAY)
        assert rows == [
            {"company": "Acme", "title": "Structural Engineering Intern, MS - Summer 2027",
             "url": "https://jobs.example/1", "location": "Boston, MA", "found": "2026-10-20", "closed": "",
             "season": "summer", "year": 2027, "degree": "masters", "field": "structural", "early": "",
             "discipline": "structural", "relevance": "strong", "tier": 1, "metro": "Boston", "standing": ""},
            {"company": "Acme", "title": "Geotechnical Co-op", "url": "", "location": "", "found": "",
             "closed": "2026-10-25", "season": "", "year": 0, "degree": "", "field": "geotechnical", "early": "",
             "discipline": "geotechnical", "relevance": "strong", "tier": 0, "metro": "", "standing": ""},
        ]

    def test_leaves_out_what_an_alert_would(self):
        entries = [
            {"title": "⭐️ Water Resources Intern", "date": "2026-10-20", "location": "New York, NY"},
            {"title": "⭐️ Accounting Intern", "date": "2026-10-20", "location": "New York, NY"},  # outside the field
            {"title": "⭐️ Civil Engineering Intern", "date": "2026-10-20", "location": "Bozeman, MT"},  # no metro
            {"title": "⭐️ Civil Engineering Intern - Summer 2026", "date": "2026-10-20",
             "location": "New York, NY"},  # that summer is over
        ]
        assert [r["title"] for r in internship_rows("Acme", entries, TODAY, "civil_design")] == [
            "Water Resources Intern"]

    def test_the_employers_sector_decides_a_title_that_names_no_discipline(self):
        entries = [{"title": "⭐️ Summer Intern 2027", "date": "2026-10-20"},
                   {"title": "⭐️ Data Analyst Intern", "date": "2026-10-20"}]
        rows = internship_rows("Acme", entries, TODAY, "civil_design")
        assert [(r["discipline"], r["relevance"]) for r in rows] == [
            ("discipline not stated", "generic"), ("adjacent", "adjacent")]
        assert internship_rows("Acme", entries, TODAY, "") == []  # an untagged employer: not known to be in the field


class TestAlertFields:
    def fields(self, **entry):
        entry = {"title": "⭐️ Civil Engineering Intern", "date": "2026-10-20", **entry}
        return alert_fields(entry, entry["title"].replace("⭐️", "").strip(), "civil_design", TODAY)

    def test_location_gives_the_metro_and_its_tier(self):
        home = self.fields(location="Hauppauge, NY")
        assert (home["tier"], home["metro"]) == (1, "New York City")
        chicago = self.fields(location="Chicago, IL")
        assert (chicago["tier"], chicago["metro"]) == (2, "Chicago")

    def test_remote_and_unstated_locations_are_kept_without_a_metro(self):
        for location in ("Remote", "Multiple Locations", ""):
            shown = self.fields(location=location)
            assert (shown["tier"], shown["metro"]) == (0, "")

    def test_a_place_no_metro_covers_is_left_out(self):
        assert self.fields(location="Bozeman, MT") is None

    def test_standing_comes_from_the_title_else_the_stored_description_verdict(self):
        assert self.fields()["standing"] == ""
        assert self.fields(standing="underclass", standing_line="Open to freshmen.")["standing"] == "underclass"
        assert self.fields(title="⭐️ Civil Engineering Intern (Rising Seniors)")["standing"] == "upperclass"

    def test_degree_fields_read_from_the_description_name_the_discipline(self):
        shown = self.fields(title="⭐️ Summer Intern", fields="environmental|civil")
        assert (shown["discipline"], shown["relevance"]) == ("environmental", "strong")

    def test_same_keys_as_the_blank_fields_other_rows_carry(self):
        assert list(self.fields()) == list(NO_ALERT_FIELDS)

    @pytest.mark.parametrize("title, sector", [
        ("Structural Engineering Intern", ""),
        ("Summer Intern 2027", "civil_design"),
        ("Data Analyst Intern", "civil_design"),
    ])
    def test_discipline_is_worded_as_the_alert_email_words_it(self, title, sector):
        verdict = relevance.classify(title, sector)
        alert = Alert("Acme", {"title": title}, "", verdict, location_filter.check("New York, NY"))
        assert discipline_label(verdict) == badges(alert)[0][0]


class TestNewGradRows:
    def test_keeps_unstarred_new_grad_engineering_roles(self):
        entries = [
            {"title": "Water Resources Engineer - New Grad (2027)", "date": "2026-10-20",
             "url": "https://jobs.example/2", "location": "Austin, TX"},
            {"title": "Early Career - Structural Design Engineer", "date": "N/A", "closed": "2026-10-25"},
            {"title": "New Grad Geotechnical Engineer", "date": "2026-09-01", "closed": "2026-09-15"},  # closed long ago
            {"title": "Senior Bridge Engineer", "date": "2026-10-20"},  # not new grad
            {"title": "Product Designer, New Grad", "date": "2026-10-20"},  # not engineering
            {"title": "Junior IT Support Engineer", "date": "2026-10-20"},  # support role
            {"title": "Software Engineer - New Grad", "date": "2026-10-20"},  # another field's engineer
            {"title": "⭐️ Civil Engineering Intern", "date": "2026-10-20"},  # internship
            "Legacy New Grad Engineer",
        ]
        rows = new_grad_rows("Acme", entries, TODAY)
        assert [(r["title"], r["found"], r["closed"]) for r in rows] == [
            ("Water Resources Engineer - New Grad (2027)", "2026-10-20", ""),
            ("Early Career - Structural Design Engineer", "", "2026-10-25"),
        ]
        assert rows[0]["url"] == "https://jobs.example/2" and rows[0]["year"] == 2027
        assert rows[0]["field"] == "water_env"
        # The alert badges are an internship's: blank here.
        assert {k: rows[0][k] for k in NO_ALERT_FIELDS} == NO_ALERT_FIELDS

    def test_description_line_lists_an_unlabeled_role(self):
        line = "Recent graduates are encouraged to apply."
        entries = [
            {"title": "Transportation Engineer", "date": "2026-10-20", "early": line},
            {"title": "Staff Geotechnical Engineer", "date": "2026-10-20", "early": line},  # the field's entry title
            {"title": "Senior Transportation Engineer", "date": "2026-10-20", "early": line},  # senior title
            {"title": "Account Executive", "date": "2026-10-20", "early": line},  # not engineering
            {"title": "Bridge Engineer", "date": "2026-10-20"},  # no line
        ]
        rows = new_grad_rows("Acme", entries, TODAY)
        assert [(r["title"], r["early"]) for r in rows] == [("Transportation Engineer", line),
                                                            ("Staff Geotechnical Engineer", line)]


class TestOtherRows:
    ENTRIES = [
        {"title": "⭐️ Structural Engineering Intern", "date": "2026-10-20"},  # internship
        {"title": "⭐️ Accounting Intern", "date": "2026-10-20"},  # an internship outside the field
        {"title": "Civil Engineer - New Grad (2027)", "date": "2026-10-20"},  # new grad
        {"title": "Transportation Engineer", "date": "2026-10-20", "early": "New grads welcome."},  # new grad by description
        {"title": "Senior Bridge Engineer", "date": "2026-10-21", "url": "https://jobs.example/3",
         "location": "Boston, MA"},
        {"title": "Account Executive ", "date": "N/A", "closed": "2026-10-25"},
        {"title": "Old Recruiter", "date": "2026-09-01", "closed": "2026-09-15"},  # closed long ago
        "Legacy string",
    ]

    def test_keeps_everything_that_is_neither_internship_nor_new_grad(self):
        rows = other_rows("Acme", self.ENTRIES, TODAY)
        assert [(r["title"], r["found"], r["closed"]) for r in rows] == [
            ("Accounting Intern", "2026-10-20", ""),  # not on the internship view, so listed here, unstarred
            ("Senior Bridge Engineer", "2026-10-21", ""),
            ("Account Executive", "", "2026-10-25"),
        ]
        assert rows[1]["url"] == "https://jobs.example/3" and rows[1]["location"] == "Boston, MA"

    def test_with_the_other_two_lists_each_posting_shows_once(self):
        shown = (internship_rows("Acme", self.ENTRIES, TODAY) + new_grad_rows("Acme", self.ENTRIES, TODAY)
                 + other_rows("Acme", self.ENTRIES, TODAY))
        assert len(shown) == 6

    def test_jobs_file_numbers_companies_like_the_page(self):
        storage = {"companies": {"Beta": [{"title": "Sales Lead", "date": "2026-10-30"}],
                                 "Gone Co": [{"title": "Analyst", "date": "2026-10-30"}]}}
        companies = [Company("Acme", "https://a", "@lever"), Company("Beta", "https://b", "@lever")]
        jobs = other_jobs(storage, companies, TODAY)
        assert jobs["fields"] == OTHER_FIELDS
        assert [dict(zip(OTHER_FIELDS, r)) for r in jobs["postings"]] == [
            {"company": 1, "title": "Sales Lead", "url": "", "location": "", "found": "2026-10-30", "closed": "",
             "field": "other"}]

    def test_jobs_file_goes_by_each_companys_sector(self):
        # "Summer Intern" is an internship at a civil firm, and just another posting at an untagged one.
        storage = {"companies": {"Acme": [{"title": "⭐️ Summer Intern", "date": "2026-10-30"}],
                                 "Beta": [{"title": "⭐️ Summer Intern", "date": "2026-10-30"}]}}
        companies = [Company("Acme", "https://a", "@lever"), Company("Beta", "https://b", "@lever")]
        jobs = other_jobs(storage, companies, TODAY, {"Acme": {"sector": "civil_design"}})
        assert [(r[0], r[1]) for r in jobs["postings"]] == [(1, "Summer Intern")]


class TestBuildPayload:
    STORAGE = {
        "companies": {"Acme": [{"title": "⭐️ Structural Engineering Intern", "date": "2026-10-30",
                                "location": "New York, NY", "standing": "underclass"},
                               {"title": "⭐️ Marketing Intern", "date": "2026-10-30", "location": "New York, NY"},
                               {"title": "Transportation Engineer, Early Career", "date": "2026-10-31"}],
                      "Metro Water": []},
        "checked": {"Acme": "2026-11-01"},
    }
    COMPANIES = [
        Company("Acme", "https://job-boards.greenhouse.io/acme?keyword=intern", "@greenhouse"),
        Company("Metro Water", "https://jobs.lever.co/metrowater", "@lever"),
    ]
    INDUSTRIES = {"Acme": {"sector": "civil_design", "tier": "top", "segment": "multidisciplinary"}}

    def payload(self, **kwargs):
        forecasts = {"Acme": Forecast("Acme", SOON, 2027, last=Opening(2026, date(2025, 11, 20), False),
                                      expected=date(2026, 11, 20))}
        icons = {"Acme": "data:image/webp;base64,AAAA"}
        now = datetime(2026, 11, 1, 17, 5)
        return build_payload(self.STORAGE, self.COMPANIES, forecasts, self.INDUSTRIES, icons, now, **kwargs)

    def test_companies_carry_tagging_links_and_forecasts(self):
        acme, water = self.payload()["companies"]
        assert (acme["sector"], acme["tier"], acme["segment"]) == ("civil_design", "top", "multidisciplinary")
        assert acme["careers"] == "https://job-boards.greenhouse.io/acme"  # keyword search dropped
        assert acme["icon"] == "data:image/webp;base64,AAAA"
        assert acme["checked"] == "2026-11-01"
        assert acme["forecast"]["expected"] == "2026-11-20"
        assert water["forecast"] is None
        assert acme["health"]["status"] == "ok"
        assert water["health"] == {"status": "stale", "since": None, "detail": "never checked"}

    def test_an_untagged_company_has_no_tier_and_an_unknown_sector(self):
        _, water = self.payload()["companies"]
        assert (water["sector"], water["tier"], water["segment"]) == ("unknown", "", "")

    def test_alert_list_tab_is_the_company_list(self):
        acme, water = self.payload(listed=["Metro Water"])["companies"]
        assert acme["listed"] is False and water["listed"] is True

    def test_without_a_company_list_every_company_is_on_the_alert_list(self):
        assert [c["listed"] for c in self.payload()["companies"]] == [True, True]

    def test_postings_are_rows_of_the_listed_fields(self):
        payload = self.payload()
        assert payload["cycle"] == 2027
        assert payload["today"] == "2026-11-01"
        [row] = payload["postings"]  # the marketing intern is outside the field
        posting = dict(zip(payload["fields"], row))
        assert posting["company"] == 0
        assert posting["title"] == "Structural Engineering Intern"

    def test_internships_carry_what_the_page_badges_and_filters_on(self):
        payload = self.payload()
        assert payload["fields"][-len(NO_ALERT_FIELDS):] == list(NO_ALERT_FIELDS)
        posting = dict(zip(payload["fields"], payload["postings"][0]))
        assert {k: posting[k] for k in NO_ALERT_FIELDS} == {
            "discipline": "structural", "relevance": "strong", "tier": 1, "metro": "New York City",
            "standing": "underclass"}

    def test_new_grad_roles_are_rows_of_the_same_fields(self):
        payload = self.payload()
        [row] = payload["newGrad"]["postings"]
        posting = dict(zip(payload["fields"], row))
        assert posting["company"] == 0
        assert posting["title"] == "Transportation Engineer, Early Career"
        assert posting["found"] == "2026-10-31"
        assert posting["discipline"] == "" and posting["tier"] == 0
        assert payload["newGrad"]["since"] >= payload["seasonStart"]

    def test_all_jobs_file_is_named_with_the_build_time(self):
        assert self.payload()["allJobs"] == {"src": "jobs.json?v=202611011705"}


class TestLoadHistory:
    def test_a_deployment_with_no_history_yet_has_no_forecasts(self):
        import pandas as pd
        from unittest.mock import patch
        from dustpan.site.build import load_history
        with patch("dustpan.analytics.build_dataset", return_value=pd.DataFrame()):
            assert load_history(["Acme"], TODAY) == ({}, [])


class TestMapData:
    def test_postings_carry_where_and_the_page_gets_the_map(self):
        from dustpan.site.places import Gazetteer
        storage = {"companies": {"Acme": [
            {"title": "⭐️ Civil Engineering Intern", "date": "2026-10-30", "location": "Santa Clara, CA +1"},
            {"title": "⭐️ Structural Intern", "date": "2026-10-30", "location": "Remote"},
            {"title": "⭐️ Geotechnical Intern", "date": "2026-10-30"},
        ]}}
        payload = build_payload(storage, [Company("Acme", "https://jobs.lever.co/acme", "@lever")], {}, {}, {},
                                datetime(2026, 11, 1, 17, 5), gazetteer=Gazetteer({"CA": {"santa clara": [40, 273]}}),
                                state_paths={"CA": "M0,0Z"})
        where = [dict(zip(payload["fields"], row))["where"] for row in payload["postings"]]
        assert where == [[0], ["remote"], []]
        assert payload["map"]["towns"] == [["Santa Clara", "CA", 40, 273]]
        assert payload["map"]["states"] == {"CA": "M0,0Z"} and payload["map"]["names"]["CA"] == "California"

    def test_no_map_without_its_data(self):
        payload = build_payload({"companies": {}}, [], {}, {}, {}, datetime(2026, 11, 1))
        assert payload["map"] is None


class TestRender:
    def test_wraps_the_body_in_a_document_with_the_data_inside(self):
        page = render({"title": "Intern </script><script>alert(1)</script>"}, "<p>__DATA__</p>")
        assert page.startswith("<!doctype html>")
        assert "<\\/script>" in page and "</script><script>" not in page
        assert "viewport-fit=cover" in page

    def test_fragment_for_artifact_previews(self):
        body = render({"a": 1}, "<p>__DATA__</p>", document=False)
        assert body == '<p>{"a":1}</p>'

    def test_refuses_nan(self):
        with pytest.raises(ValueError):
            render({"season": float("nan")}, "<p>__DATA__</p>")

    def test_template_needs_the_marker(self):
        with pytest.raises(ValueError):
            render({}, "<p>no marker</p>")

    def test_real_template_has_one_marker_and_a_title(self):
        template = TEMPLATE.read_text(encoding="utf-8")
        assert template.count("__DATA__") == 1
        assert template.startswith("<title>__DISPLAY_NAME__</title>")
        json.loads(render({"x": 1}, template, document=False).split('id="dustpan-data">')[1].split("</script>")[0])

    def test_page_takes_its_name_and_links_from_branding(self, monkeypatch):
        monkeypatch.setenv("DUSTPAN_REPO", "example-owner/example-repo")
        page = render({"x": 1}, TEMPLATE.read_text(encoding="utf-8"), document=False)
        assert page.startswith(f"<title>{branding.DISPLAY_NAME}</title>")
        assert not re.search(r"__[A-Z_]+__", page)  # every marker filled
        repos = set(re.findall(r'https://github\.com/[^"\s<]+', page))
        assert repos == {"https://github.com/example-owner/example-repo"}
        assert "robotics" not in page.lower() and "humanoid" not in page.lower()

    def test_a_job_title_is_never_read_as_a_marker(self):
        page = render({"title": "__REPO_URL__ Intern"}, "<p>__DATA__</p>", document=False)
        assert page == '<p>{"title":"__REPO_URL__ Intern"}</p>'

    def test_template_reads_every_alert_field_and_has_its_filters(self):
        template = TEMPLATE.read_text(encoding="utf-8")
        for name in NO_ALERT_FIELDS:
            assert f'at("{name}"' in template
        for picker in ("discipline", "metro", "standing"):
            assert f'<select class="pick" id="{picker}"' in template
        assert "Open to underclassmen" in template and "Needs junior/senior" in template
