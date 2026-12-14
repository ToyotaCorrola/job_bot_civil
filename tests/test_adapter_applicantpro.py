"""Tests for dustpan/adapters/applicantpro.py (HTTP mocked)."""
from unittest.mock import MagicMock, patch

import pytest

from dustpan.adapters import ADAPTERS
from dustpan.adapters.applicantpro import fetch, location, site_id, site_root

PAGE = ('<script>window.config = {"root_domain_title":"isolved Talent Acquisition","root_domain_id":"4",'
        '"organization_id":"3377","domain_id":"4243"};</script>')


def job(key, title, city="Winthrop", state="MA", **extra):
    return {"id": key, "title": title, "city": city, "abbreviation": state, "iso3": "USA",
            "jobLocation": f"{city}, {state}, United States", "jobUrl": f"https://acme.applicantpro.com/jobs/{key}", **extra}


def responses(page, payload):
    first, second = MagicMock(), MagicMock()
    first.text = page
    second.json.return_value = payload
    return [first, second]


def test_registered():
    assert ADAPTERS["applicantpro"] is fetch


@pytest.mark.parametrize("url", [
    "https://acme.applicantpro.com/jobs/",
    "https://acme.applicantpro.com/pages/Careers/",
    "https://ACME.applicantpro.com",
])
def test_site_root(url):
    assert site_root(url) == "https://acme.applicantpro.com"


@pytest.mark.parametrize("url", ["https://www.applicantpro.com/jobs/", "https://careers.acme.com/jobs", "https://applicantpro.com"])
def test_other_urls_refused(url):
    with pytest.raises(ValueError):
        site_root(url)


def test_site_id_is_the_company_site_not_the_vendor_root():
    assert site_id(PAGE) == "4243"
    with pytest.raises(ValueError):
        site_id("<html>no ids here</html>")


def test_location():
    assert location(job(1, "x")) == "Winthrop, MA"
    assert location({"city": "", "jobLocation": "Remote,  United States"}) == "Remote, United States"


def test_fetch_reads_the_whole_board_in_one_request():
    payload = {"success": True, "data": {"jobCount": 2, "jobs": [
        job(4115260, "Co-op  Program Machine Shop Assistant"), job(4115300, "Intern, Water Quality Sampling", "Southborough"),
        {"id": None, "title": "Broken"}]}}
    with patch("dustpan.adapters.applicantpro.get", side_effect=responses(PAGE, payload)) as get:
        postings = fetch("https://acme.applicantpro.com/jobs/")
    assert [(p.id, p.title, p.location, p.url) for p in postings] == [
        ("applicantpro:4115260", "Co-op Program Machine Shop Assistant", "Winthrop, MA",
         "https://acme.applicantpro.com/jobs/4115260"),
        ("applicantpro:4115300", "Intern, Water Quality Sampling", "Southborough, MA",
         "https://acme.applicantpro.com/jobs/4115300")]
    assert get.call_args_list[0].args == ("https://acme.applicantpro.com/jobs/",)
    assert get.call_args_list[1].args == ("https://acme.applicantpro.com/core/jobs/4243",)
    assert get.call_args_list[1].kwargs["params"] == {"getParams": "{}"}


def test_fetch_empty_board():
    with patch("dustpan.adapters.applicantpro.get", side_effect=responses(PAGE, {"data": {"jobs": []}})):
        assert fetch("https://acme.applicantpro.com/jobs/") == []
