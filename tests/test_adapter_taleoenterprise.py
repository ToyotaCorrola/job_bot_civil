"""Tests for dustpan/adapters/taleoenterprise.py (HTTP mocked)."""
from unittest.mock import MagicMock, patch

import pytest

from dustpan.adapters import ADAPTERS
from dustpan.adapters.taleoenterprise import (PAGE_SIZE, fetch, location, parse, portal_number, search_body,
                                            section_request, tidy_location)

URL = "https://acme.taleo.net/careersection/ex/jobsearch.ftl?lang=en&keyword=intern"
PAGE = "<script>var _ftl = {portalNo: '101430233'}; window.location='/careersection/ex/jobsearch.ftl?portal=101430233';</script>"


def entry(contest, title, *places, linked=0):
    return {"jobId": f"7{contest}", "contestNo": contest, "column": [title, __import__("json").dumps(list(places)), "Dec 11, 2026"],
            "linkedColumn": linked, "locationsColumns": [1]}


def page_response():
    mock = MagicMock()
    mock.text = PAGE
    return mock


def response(entries, total):
    mock = MagicMock()
    mock.json.return_value = {"requisitionList": entries, "pagingData": {"currentPageNo": 1, "pageSize": 25, "totalCount": total}}
    return mock


def test_registered():
    assert ADAPTERS["taleoenterprise"] is fetch


def test_section_request():
    assert section_request(URL) == ("https://acme.taleo.net", "ex", "intern")
    assert section_request("https://acme.taleo.net/careersection/2/jobdetail.ftl?job=123") == ("https://acme.taleo.net", "2", "")


@pytest.mark.parametrize("url", [
    "https://acme.taleo.net/",
    "https://phh.tbe.taleo.net/phh01/ats/careers/v2/searchResults?org=ACME&cws=37",
    "https://careers.acme.com/careersection/ex/jobsearch.ftl",
])
def test_other_urls_refused(url):
    with pytest.raises(ValueError):
        section_request(url)


def test_portal_number():
    assert portal_number(PAGE) == "101430233"
    with pytest.raises(ValueError):
        portal_number("<html></html>")


@pytest.mark.parametrize("raw, place", [
    ("United States-California-Los Angeles", "Los Angeles, California"),
    ("United States-North Carolina-Winston-Salem", "Winston-Salem, North Carolina"),
    ("Canada-Ontario-Toronto", "Toronto, Canada"),
    ("United States-Nebraska", "Nebraska"),
    ("Multiple Locations", "Multiple Locations"),
])
def test_tidy_location(raw, place):
    assert tidy_location(raw) == place


def test_location_lists_each_place_once():
    job = entry("1", "x", "United States-New York-New York", "United States-New Jersey-Newark", "United States-New York-New York")
    assert location(job) == "New York, New York; Newark, New Jersey"
    assert location({"column": ["x", "not json"], "locationsColumns": [1]}) == "not json"
    assert location({"column": ["x"], "locationsColumns": [4]}) == ""


def test_parse_uses_the_linked_column_for_the_title():
    job = {"contestNo": "198625", "column": ["Dec 11, 2026", "Site  Civil Intern", '["United States-Colorado-Denver"]'],
           "linkedColumn": 1, "locationsColumns": [2]}
    postings = parse({"requisitionList": [job, {"contestNo": "", "column": ["x"]}]}, "https://acme.taleo.net", "ex")
    assert [(p.id, p.title, p.location, p.url) for p in postings] == [(
        "taleoenterprise:198625", "Site Civil Intern", "Denver, Colorado",
        "https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=198625")]


def test_fetch_sends_the_pages_own_search_and_pages_to_the_total():
    first = [entry(str(i), f"Intern {i}", "United States-Nebraska-Omaha") for i in range(1, PAGE_SIZE + 1)]
    with patch("dustpan.adapters.taleoenterprise.get", return_value=page_response()) as get, \
         patch("dustpan.adapters.taleoenterprise.post", side_effect=[
             response(first, PAGE_SIZE + 1), response([entry("900", "Co-op", "United States-New York-Albany")], PAGE_SIZE + 1)]) as post:
        postings = fetch(URL)
    assert len(postings) == PAGE_SIZE + 1 and postings[-1].location == "Albany, New York"
    assert get.call_args.args == ("https://acme.taleo.net/careersection/ex/jobsearch.ftl",)
    call = post.call_args_list[0]
    assert call.args == ("https://acme.taleo.net/careersection/rest/jobboard/searchjobs",)
    assert call.kwargs["params"] == {"lang": "en", "portal": "101430233"}
    assert call.kwargs["json"] == search_body("intern", 1)
    assert post.call_args_list[1].kwargs["json"]["pageNo"] == 2


def test_fetch_empty_search():
    with patch("dustpan.adapters.taleoenterprise.get", return_value=page_response()), \
         patch("dustpan.adapters.taleoenterprise.post", return_value=response([], 0)):
        assert fetch(URL) == []
