"""Tests for dustpan/adapters/usajobs.py (HTTP mocked with recorded-shape API responses)."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dustpan.adapters import ADAPTERS, usajobs
from dustpan.adapters.base import missing_env
from dustpan.adapters.usajobs import MissingKey, api_params, fetch, parse
from dustpan.models import Company
from dustpan.scraping import board_of, get_board_jobs, runnable

FIXTURES = Path(__file__).parent / "fixtures"
SITE = "https://www.usajobs.gov/search/results/?a=ARCE&hp=student"


def page(number):
    return json.loads((FIXTURES / f"usajobs_search_page{number}.json").read_text(encoding="utf-8"))


def response(payload):
    mock = MagicMock()
    mock.json.return_value = payload
    return mock


@pytest.fixture()
def key(monkeypatch):
    monkeypatch.setenv("USAJOBS_API_KEY", "secret-key")
    monkeypatch.setenv("USAJOBS_USER_AGENT_EMAIL", "owner@example.com")


@pytest.fixture()
def no_key(monkeypatch):
    monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    monkeypatch.delenv("USAJOBS_USER_AGENT_EMAIL", raising=False)


def test_registered():
    assert ADAPTERS["usajobs"] is fetch
    assert board_of("@usajobs->FILTER:student") == "usajobs"


class TestParams:
    def test_search_page_parameters_get_their_api_names(self):
        url = "https://www.usajobs.gov/search/results/?a=ARCE&hp=student&j=0810&j=0819&k=civil&l=New%20York&p=3"
        assert api_params(url) == {"Organization": "ARCE", "HiringPath": "student", "JobCategoryCode": "0810;0819",
                                   "Keyword": "civil", "LocationName": "New York"}

    def test_agency_and_department_both_select_the_organization(self):
        assert api_params("https://www.usajobs.gov/search/results/?d=GS&a=IN08") == {"Organization": "GS;IN08"}

    def test_api_url_parameters_pass_through(self):
        url = "https://data.usajobs.gov/api/search?Organization=EP00&HiringPath=student&Page=2&ResultsPerPage=10"
        assert api_params(url) == {"Organization": "EP00", "HiringPath": "student"}

    def test_other_sites_refused(self):
        with pytest.raises(ValueError):
            api_params("https://careers.example.com/search?a=ARCE")


class TestParse:
    def test_reads_key_title_page_and_description(self):
        first = parse(page(1))[0]
        assert first.id == "usajobs:801234500"
        assert first.title == "Student Trainee (Civil Engineering)"
        assert first.url == "https://www.usajobs.gov:443/job/801234500"
        assert "bachelor's degree in Civil Engineering" in first.description
        assert "Pathways Internship" in first.description and "Prepares drawings in CAD." in first.description

    def test_lists_each_duty_station_once(self):
        first, second = parse(page(1))
        assert first.location == "New York, New York; Baltimore, Maryland"
        assert second.location == "Concord, Massachusetts"

    def test_falls_back_to_the_display_location(self):
        assert parse(page(2))[0].location == "Sacramento, California"

    def test_counts_duty_stations_past_the_limit(self):
        body = page(1)
        body["SearchResult"]["SearchResultItems"][0]["MatchedObjectDescriptor"]["PositionLocation"] = [
            {"LocationName": f"Town {i}, Ohio"} for i in range(usajobs.MAX_PLACES + 4)]
        assert parse(body)[0].location.endswith(f"Town {usajobs.MAX_PLACES - 1}, Ohio +4")

    def test_skips_entries_without_a_key_or_title(self):
        assert [p.id for p in parse(page(2))] == ["usajobs:801239999", "usajobs:801234500"]

    def test_empty_response(self):
        assert parse({}) == [] and parse({"SearchResult": {"SearchResultItems": []}}) == []


class TestFetch:
    def test_reads_every_page_once_with_the_key(self, key):
        with patch("dustpan.adapters.usajobs.get", side_effect=[response(page(1)), response(page(2))]) as get:
            postings = fetch(SITE)
        assert [p.id for p in postings] == ["usajobs:801234500", "usajobs:801234777", "usajobs:801239999"]
        assert get.call_count == 2
        first = get.call_args_list[0]
        assert first.args == ("https://data.usajobs.gov/api/search",)
        assert first.kwargs["params"] == {"Organization": "ARCE", "HiringPath": "student",
                                          "ResultsPerPage": "500", "Page": "1"}
        assert first.kwargs["headers"] == {"Host": "data.usajobs.gov", "User-Agent": "owner@example.com",
                                           "Authorization-Key": "secret-key"}
        assert get.call_args_list[1].kwargs["params"]["Page"] == "2"

    def test_one_page_is_one_request(self, key):
        body = page(2)
        body["SearchResult"]["UserArea"]["NumberOfPages"] = "1"
        with patch("dustpan.adapters.usajobs.get", return_value=response(body)) as get:
            fetch(SITE)
        assert get.call_count == 1

    def test_metros_argument_narrows_by_location(self, key):
        with patch("dustpan.adapters.usajobs.get", return_value=response({})) as get:
            fetch(SITE, "metros")
        params = get.call_args.kwargs["params"]
        assert params["Radius"] == str(usajobs.METRO_RADIUS)
        names = params["LocationName"].split(";")
        assert "New York, New York" in names and "Chicago, Illinois" in names
        assert "Albany, New York" not in names  # a tier 3 metro

    def test_a_row_location_wins_over_metros(self, key):
        with patch("dustpan.adapters.usajobs.get", return_value=response({})) as get:
            fetch(SITE + "&l=Boston", "metros")
        assert get.call_args.kwargs["params"]["LocationName"] == "Boston"

    def test_without_a_key_it_refuses(self, no_key):
        with patch("dustpan.adapters.usajobs.get") as get:
            with pytest.raises(MissingKey):
                fetch(SITE)
        get.assert_not_called()

    def test_row_runs_through_the_board_reader(self, key):
        notes = []
        with patch("dustpan.adapters.usajobs.get", side_effect=[response(page(1)), response(page(2))]):
            titles, ids, locations, urls, _ = get_board_jobs("USACE", SITE, "@usajobs->FILTER:student|pathways", notes)
        assert titles == ["⭐️ Student Trainee (Civil Engineering)", "⭐️ Student Trainee (Administrative Support)",
                          "⭐️ Pathways Intern (Hydrology)"]
        assert locations[0] == "New York, New York; Baltimore, Maryland"
        assert notes[0] == {"standing": "underclass", "fields": "civil",
                            "standing_line": "Sophomores, juniors and seniors may apply."}
        assert notes[2]["standing"] == "upperclass"


class TestSkippedWithoutKey:
    ROWS = [Company("USACE", SITE, "@usajobs"), Company("Acme", "https://job-boards.greenhouse.io/acme", "@greenhouse"),
            Company("Page", "https://example.com/careers", "CSS:h3")]

    def test_rows_are_left_out_and_logged_once(self, no_key, caplog):
        assert missing_env("usajobs") == ["USAJOBS_API_KEY", "USAJOBS_USER_AGENT_EMAIL"]
        with caplog.at_level("WARNING"):
            kept = runnable(self.ROWS + [Company("EPA", SITE, "@usajobs")])
        assert [c.name for c in kept] == ["Acme", "Page"]
        warnings = [r.getMessage() for r in caplog.records if "Skipping" in r.getMessage()]
        assert len(warnings) == 1 and "USACE, EPA" in warnings[0] and "USAJOBS_API_KEY" in warnings[0]

    def test_rows_run_once_the_key_is_set(self, key):
        assert missing_env("usajobs") == []
        assert runnable(self.ROWS) == self.ROWS

    def test_a_skipped_row_is_neither_a_failure_nor_a_closure(self, no_key, tmp_path):
        from dustpan.scraping import ScrapeManager

        storage = tmp_path / "storage.json"
        stored = {"companies": {"USACE": [{"title": "⭐️ Student Trainee", "date": "2026-12-01", "id": "usajobs:1"}]}}
        storage.write_text(json.dumps(stored), encoding="utf-8")
        config = tmp_path / "config.json"
        config.write_text("{}", encoding="utf-8")
        result = ScrapeManager(config).scrape_companies([Company("USACE", SITE, "@usajobs")], str(storage), max_workers=1)
        assert result["data"]["companies"] == stored["companies"]
        assert "USACE" not in result["data"].get("failing", {})
        assert not result["new_jobs"]["companies"]


class TestCheckCommand:
    def test_reports_each_row(self, key, tmp_path, capsys):
        rows = tmp_path / "rows.csv"
        rows.write_text(f"Name,Link,ClassName\nUSACE,{SITE},@usajobs\nNobody,{SITE}&a=ZZ99,@usajobs\n", encoding="utf-8")
        with patch("dustpan.adapters.usajobs.get", side_effect=[response(page(1)), response(page(2)), response({})]):
            assert usajobs.main([str(rows)]) == 0
        out = capsys.readouterr().out
        assert "ok     USACE: 3 postings, 3 student roles" in out
        assert "EMPTY  Nobody: 0 postings" in out and "1 row(s) read nothing" in out

    def test_needs_the_key(self, no_key, tmp_path, capsys):
        assert usajobs.main([str(tmp_path / "rows.csv")]) == 1
        assert "USAJOBS_API_KEY" in capsys.readouterr().out
