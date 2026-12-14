"""Tests for dustpan/adapters/ukg.py (HTTP mocked)."""
from unittest.mock import MagicMock, patch

import pytest

from dustpan.adapters import ADAPTERS
from dustpan.adapters.ukg import PAGE_SIZE, board_base, fetch, location, search_body
from dustpan.scraping import board_of, get_board_jobs

BOARD = "https://recruiting.ultipro.com/ACM1000ACME/JobBoard/e91a4e74-901c-48b2-bc05-892991d3ef15/"


def office(city, state, country="United States"):
    return {"LocalizedDescription": f"{city} office",
            "Address": {"City": city, "State": {"Code": state, "Name": state}, "Country": {"Code": "USA", "Name": country}}}


def opportunity(key, title, *offices, brief=""):
    return {"Id": key, "Title": title, "Locations": list(offices), "BriefDescription": brief,
            "RequisitionNumber": "R1", "FullTime": True}


def response(payload):
    mock = MagicMock()
    mock.json.return_value = payload
    return mock


def test_registered():
    assert ADAPTERS["ukg"] is fetch
    assert board_of("@ukg->FILTER:intern") == "ukg"


@pytest.mark.parametrize("url", [
    BOARD,
    BOARD.rstrip("/"),
    BOARD + "?q=intern",
    BOARD + "OpportunityDetail?opportunityId=abc",
])
def test_board_base(url):
    assert board_base(url) == BOARD


def test_ukg_net_host_is_a_board_too():
    url = "https://acme.rec.pro.ukg.net/ACM1501ACME/JobBoard/44c6b7ed-cc49-4627-8bf6-667350b560ee/"
    assert board_base(url + "?q=intern") == url


def test_recruiting2_host_is_kept():
    url = "https://recruiting2.ultipro.com/LJA1000/JobBoard/d412e071-8074-41d9-90fd-4429decd075e/"
    assert board_base(url) == url


@pytest.mark.parametrize("url", [
    "https://recruiting.ultipro.com/ACM1000ACME/",
    "https://careers.acme.com/jobs",
    "https://acme.ukg.net/ta/123.careers",
])
def test_other_urls_refused(url):
    with pytest.raises(ValueError):
        board_base(url)


class TestLocation:
    def test_city_and_state(self):
        assert location(opportunity("1", "x", office("Portland", "ME"))) == "Portland, ME"

    def test_every_office_once(self):
        job = opportunity("1", "x", office("Providence", "RI"), office("Burlington", "MA"), office("Providence", "RI"))
        assert location(job) == "Providence, RI; Burlington, MA"

    def test_counts_offices_past_the_limit(self):
        job = opportunity("1", "x", *[office(f"Town{i}", "OH") for i in range(15)])
        assert location(job).endswith("Town11, OH +3")

    def test_falls_back_to_the_description(self):
        job = {"Locations": [{"LocalizedDescription": "Remote  - East Coast", "Address": None}]}
        assert location(job) == "Remote - East Coast"

    def test_no_locations(self):
        assert location({"Locations": None}) == ""


class TestFetch:
    def test_reads_title_place_page_and_description(self):
        payload = {"totalCount": 2, "opportunities": [
            opportunity("ffe9", "Structural  Engineering Internship", office("Portland", "ME"),
                        brief="Open to  all class years."),
            opportunity("", "No id"), opportunity("aaa1", ""),
        ]}
        with patch("dustpan.adapters.ukg.post", return_value=response(payload)) as post:
            postings = fetch(BOARD + "?q=intern")
        assert [(p.id, p.title, p.location, p.url, p.description) for p in postings] == [
            ("ukg:ffe9", "Structural Engineering Internship", "Portland, ME",
             BOARD + "OpportunityDetail?opportunityId=ffe9", "Open to all class years.")]
        assert post.call_args.args == (BOARD + "JobBoardView/LoadSearchResults",)
        assert post.call_args.kwargs["json"] == search_body("intern", 0)

    def test_pages_until_the_total(self):
        pages = [
            {"totalCount": PAGE_SIZE + 1, "opportunities": [opportunity(f"a{i}", f"Job {i}") for i in range(PAGE_SIZE)]},
            {"totalCount": PAGE_SIZE + 1, "opportunities": [opportunity("last", "Last Job")]},
        ]
        with patch("dustpan.adapters.ukg.post", side_effect=[response(p) for p in pages]) as post:
            postings = fetch(BOARD)
        assert len(postings) == PAGE_SIZE + 1 and postings[-1].id == "ukg:last"
        assert [c.kwargs["json"]["opportunitySearch"]["Skip"] for c in post.call_args_list] == [0, PAGE_SIZE]

    def test_empty_board(self):
        with patch("dustpan.adapters.ukg.post", return_value=response({"totalCount": 0, "opportunities": []})):
            assert fetch(BOARD) == []

    def test_row_reads_both_boards_and_notes_standing(self):
        other = BOARD.replace("e91a4e74", "0dfa0f6d")
        first = {"totalCount": 1, "opportunities": [opportunity(
            "i1", "Civil Engineering Intern", office("Newark", "NJ"), brief="Rising juniors and seniors only.")]}
        second = {"totalCount": 1, "opportunities": [opportunity("e1", "Project Engineer", office("Tampa", "FL"))]}
        notes = []
        with patch("dustpan.adapters.ukg.post", side_effect=[response(first), response(second)]):
            titles, ids, locations, _, _ = get_board_jobs("Acme", f"{BOARD}->{other}", "@ukg", notes)
        assert titles == ["⭐️ Civil Engineering Intern", "Project Engineer"]
        assert ids == ["ukg:i1", "ukg:e1"] and locations == ["Newark, NJ", "Tampa, FL"]
        assert notes[0]["standing"] == "upperclass"
