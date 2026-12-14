"""Tests for dustpan/adapters/neogov.py (HTTP mocked)."""
from unittest.mock import MagicMock, patch

import pytest

from dustpan.adapters import ADAPTERS
from dustpan.adapters.neogov import LIST, agency_request, fetch, location, parse
from dustpan.scraping import board_of, get_board_jobs

SITE = "https://www.governmentjobs.com/careers/mbtama"


def item(key, title, place="10 Park Plaza, Boston", entry="Supports the capital program."):
    return f"""
    <li class="list-item" data-job-id="{key}">
      <h3 class="job-item-link-container">
        <a class="item-details-link" data-department-name="Capital Delivery"
           href="/careers/mbtama/jobs/{key}/{title.lower().replace(' ', '-')}">{title}</a>
      </h3>
      <ul class="list-meta">
        <li>{place}</li>
        <li>Full-Time <span>-</span> $25.00 Hourly</li>
        <li class="categories-list">Category: Engineering</li>
        <li>Department: Capital Delivery</li>
      </ul>
      <div class="list-entry">{entry}</div>
      <div class="list-published"><span>Posted 2 days ago</span></div>
    </li>"""


def page(*items):
    return '<div id="job-list-container"><ul class="search-results-listing-container">' + "".join(items) + "</ul></div>"


def response(html):
    mock = MagicMock()
    mock.text = html
    return mock


def test_registered():
    assert ADAPTERS["neogov"] is fetch
    assert board_of("@neogov:Boston, MA->FILTER:intern") == "neogov"


class TestRequest:
    def test_agency_from_the_career_site(self):
        assert agency_request(SITE) == ("mbtama", [])
        assert agency_request(SITE + "/jobs/5467964/some-job") == ("mbtama", [])

    def test_filters_pass_through_but_paging_does_not(self):
        url = SITE + "?keyword=intern&department[0]=Engineering&page=3&sort=Salary&pagetype=jobOpportunitiesJobs"
        assert agency_request(url) == ("mbtama", [("keyword", "intern"), ("department[0]", "Engineering")])

    @pytest.mark.parametrize("url", [
        "https://www.governmentjobs.com/",
        "https://www.governmentjobs.com/jobs/1234",
        "https://careers.example.gov/careers/mbtama",
    ])
    def test_other_urls_refused(self, url):
        with pytest.raises(ValueError):
            agency_request(url)


class TestLocation:
    def test_keeps_a_location_that_names_its_state(self):
        assert location("Oakland, CA", "Boston, MA") == "Oakland, CA"
        assert location("Rockville, Maryland", "Boston, MA") == "Rockville, Maryland"
        assert location("255 Rockville Pike, Rockville, MD 20850", "x") == "255 Rockville Pike, Rockville, MD 20850"

    def test_home_stands_in_when_no_state_is_named(self):
        assert location("10 Park Plaza, Boston", "Boston, MA") == "Boston, MA"
        assert location("", "Boston, MA") == "Boston, MA"
        assert location("Countywide", "Los Angeles, CA") == "Los Angeles, CA"

    @pytest.mark.parametrize("shown", [
        "County of San Diego, CA", "Pasadena City Hall, CA", "California 90017, CA",
        "Various locations throughout Baltimore County, MD", "Multiple locations in King County, WA",
    ])
    def test_home_stands_in_for_the_agencys_own_area(self, shown):
        assert location(shown, "Home, ST") == "Home, ST"
        assert location(shown) == shown

    def test_a_named_county_elsewhere_is_kept(self):
        assert location("Cumberland County, PA", "Harrisburg, PA") == "Cumberland County, PA"

    def test_without_a_home_the_text_is_kept(self):
        assert location("10  Park Plaza,  Boston") == "10 Park Plaza, Boston"


class TestParse:
    def test_reads_key_title_place_page_and_opening_lines(self):
        postings = parse(page(item("5467964", "Civil Engineering Intern", entry="Open to  all class years.")), "Boston, MA")
        assert [(p.id, p.title, p.location, p.url, p.description) for p in postings] == [(
            "neogov:5467964", "Civil Engineering Intern", "Boston, MA",
            "https://www.governmentjobs.com/careers/mbtama/jobs/5467964/civil-engineering-intern",
            "Open to all class years.")]

    def test_empty_page(self):
        assert parse("<div>No jobs found</div>") == []

    def test_item_without_a_title_link_is_skipped(self):
        assert parse('<ul><li class="list-item" data-job-id="1"><h3>Broken</h3></li></ul>') == []


class TestFetch:
    def test_pages_until_one_is_empty(self):
        pages = [page(item("1", "Track Engineer"), item("2", "Summer Intern")), page(item("3", "Planner")), page()]
        with patch("dustpan.adapters.neogov.get", side_effect=[response(p) for p in pages]) as get, \
             patch("dustpan.adapters.base.time.sleep"):
            postings = fetch(SITE + "?keyword=engineer", "Boston, MA")
        assert [p.id for p in postings] == ["neogov:1", "neogov:2", "neogov:3"]
        assert [dict(c.kwargs["params"])["page"] for c in get.call_args_list] == ["1", "2", "3"]
        first = get.call_args_list[0]
        assert first.args == (LIST,)
        assert dict(first.kwargs["params"])["agency"] == "mbtama"
        assert dict(first.kwargs["params"])["keyword"] == "engineer"
        assert dict(first.kwargs["params"])["sort"] == "PositionTitle"
        assert first.kwargs["headers"]["X-Requested-With"] == "XMLHttpRequest"

    def test_a_repeated_last_page_ends_the_walk(self):
        same = page(item("1", "Track Engineer"))
        with patch("dustpan.adapters.neogov.get", side_effect=[response(same), response(same)]) as get, \
             patch("dustpan.adapters.base.time.sleep"):
            assert len(fetch(SITE)) == 1
        assert get.call_count == 2

    def test_row_with_home_and_filter(self):
        pages = [page(item("1", "TRACK ENGINEER"), item("2", "ENGINEERING AIDE", place="Countywide")), page()]
        with patch("dustpan.adapters.neogov.get", side_effect=[response(p) for p in pages]), \
             patch("dustpan.adapters.base.time.sleep"):
            titles, ids, locations, urls, _ = get_board_jobs(
                "LA County", "https://www.governmentjobs.com/careers/lacounty",
                "@neogov:Los Angeles, CA->FILTER:intern|aide")
        assert titles == ["⭐️ ENGINEERING AIDE"] and ids == ["neogov:2"] and locations == ["Los Angeles, CA"]
