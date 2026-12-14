"""Tests for dustpan/adapters/ukgready.py (HTTP mocked)."""
from unittest.mock import MagicMock, patch

import pytest

from dustpan.adapters import ADAPTERS
from dustpan.adapters.ukgready import PAGE_SIZE, company_request, fetch, location

URL = "https://secure4.saashr.com/ta/6162827.careers?CareersSearch&ein_id=68164544"
API = "https://secure4.saashr.com/ta/rest/ui/recruitment/companies/%7C6162827/job-requisitions"


def requisition(key, title, city="Woodbridge", state="NJ", text=""):
    return {"id": key, "job_title": title, "job_description": text,
            "location": {"city": city, "state": state, "country": "USA", "zip": "07095"}}


def response(requisitions, total):
    mock = MagicMock()
    mock.json.return_value = {"job_requisitions": requisitions, "_paging": {"offset": 1, "size": PAGE_SIZE, "total": total}}
    return mock


def test_named_company_on_the_entertimeonline_host():
    assert company_request("https://secure2.entertimeonline.com/ta/Acme.careers?CareersSearch") == (
        "https://secure2.entertimeonline.com", "Acme", {})


def test_registered():
    assert ADAPTERS["ukgready"] is fetch


def test_company_request():
    assert company_request(URL) == ("https://secure4.saashr.com", "6162827", {"ein_id": "68164544"})
    assert company_request("https://prd01-hcm01.prd.mykronos.com/ta/6114092.careers?CareersSearch") == (
        "https://prd01-hcm01.prd.mykronos.com", "6114092", {})


@pytest.mark.parametrize("url", [
    "https://secure4.saashr.com/ta/careers",
    "https://careers.acme.com/ta/6162827.careers",
    "https://recruiting.ultipro.com/ACM1000/JobBoard/e91a4e74-901c-48b2-bc05-892991d3ef15/",
])
def test_other_urls_refused(url):
    with pytest.raises(ValueError):
        company_request(url)


def test_location():
    assert location(requisition(1, "x")) == "Woodbridge, NJ"
    assert location({"location": None}) == ""


def test_fetch_reads_title_place_page_and_description():
    with patch("dustpan.adapters.ukgready.get", return_value=response(
            [requisition(2185063232, "Summer  Aide / Intern", text="Open to  all class years."),
             {"id": 5, "job_title": ""}], 1)) as get:
        postings = fetch(URL)
    assert [(p.id, p.title, p.location, p.url, p.description) for p in postings] == [(
        "ukgready:2185063232", "Summer Aide / Intern", "Woodbridge, NJ",
        "https://secure4.saashr.com/ta/6162827.careers?ShowJob=2185063232&ein_id=68164544", "Open to all class years.")]
    assert get.call_args.args == (API,)
    assert get.call_args.kwargs["params"] == {"offset": 1, "size": PAGE_SIZE, "ein_id": "68164544"}


def test_pages_are_numbered_from_one_until_the_total():
    pages = [response([requisition(i, f"Job {i}") for i in range(1, PAGE_SIZE + 1)], PAGE_SIZE + 2),
             response([requisition(900, "Intern"), requisition(901, "Co-op")], PAGE_SIZE + 2)]
    with patch("dustpan.adapters.ukgready.get", side_effect=pages) as get:
        postings = fetch(URL)
    assert len(postings) == PAGE_SIZE + 2
    assert [c.kwargs["params"]["offset"] for c in get.call_args_list] == [1, 2]


def test_empty_board():
    with patch("dustpan.adapters.ukgready.get", return_value=response([], 0)):
        assert fetch(URL) == []
