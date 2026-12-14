"""Tests for dustpan/discovery/tracked.py — skipping companies companies.csv already has."""
import json

from dustpan.discovery.sources import Candidate
from dustpan.discovery.tracked import TrackedIndex
from dustpan.models import Company

COMPANIES = [
    Company("Summit", "https://job-boards.greenhouse.io/summit?keyword=intern", "@greenhouse"),
    Company("1x", "https://jobs.ashbyhq.com/1x", "@ashby->FILTER:intern"),
    Company("Ironbridge", "https://careers.ironbridge.com/search-jobs", "@talentbrew"),
    Company("Welch's", "https://job-boards.greenhouse.io/welchsinc?keyword=intern", "@greenhouse"),
    Company("Path Engineering", "https://jobs.lever.co/path-engineering", "@lever"),
    Company("Ambi Engineering", "https://jobs.lever.co/ambiengineering", "@lever"),
    Company("Hudson River Trading", "https://job-boards.greenhouse.io/embed/job_board?for=wehrtyou->"
            "https://job-boards.greenhouse.io/embed/job_board?for=wehrtyou&page=2", "@greenhouse"),
]


def index(active=("Summit", "1x", "Ironbridge", "Path Engineering", "Ambi Engineering")):
    return TrackedIndex(COMPANIES, active)


def candidate(name, website="", former=()):
    return Candidate(name=name, website=website, source="seeds", former_names=list(former))


def test_same_name():
    match = index().match(candidate("summit", "https://www.summitengineering.com"))
    assert (match.tracked.name, match.why) == ("Summit", "same name, 'summit'")


def test_a_name_alike_without_suffixes_is_only_similar():
    # Not enough to skip: Navier AI (navier.ai) is not the tracked Navier boat maker.
    summit = candidate("Summit Engineering", "https://www.summitengineering.com")
    assert index().match(summit) is None
    similar = index().similar(summit)
    assert (similar.tracked.name, similar.why) == ("Summit", "similar name, 'summit'")


def test_legal_suffix_and_punctuation_are_ignored():
    assert index().match(candidate("Ambi Engineering, Inc.", "https://ambiengineering.com")).tracked.name == "Ambi Engineering"
    assert index().match(candidate("Welch’s")).tracked.name == "Welch's"


def test_same_domain_as_a_tracked_careers_site():
    match = index().match(candidate("Totally Renamed Co", "https://www.ironbridge.com"))
    assert (match.tracked.name, match.why) == ("Ironbridge", "same domain, ironbridge.com")


def test_domain_label_equal_to_a_tracked_board_slug():
    match = index().match(candidate("1X Technologies", "https://www.1x.tech"))
    assert match.tracked.name == "1x"
    assert match.why == "its name or domain is the board slug '1x'"


def test_former_names_count():
    match = index().match(candidate("Hudson Labs", "https://hudson.example", former=["Hudson River Trading"]))
    assert match.tracked.name == "Hudson River Trading"


def test_short_cores_do_not_collide():
    # PathAI (pathology) is not Path Engineering, though both cores are "path".
    assert index().match(candidate("PathAI", "https://www.pathai.com")) is None
    assert index().similar(candidate("PathAI", "https://www.pathai.com")) is None
    assert index().match(candidate("Acme Engineering", "https://acme.com")) is None


def test_job_board_hosts_are_not_company_domains():
    # A candidate whose "website" is a Greenhouse board must not match every Greenhouse row.
    assert index().match(candidate("Newco", "https://job-boards.greenhouse.io/newco")) is None


def test_match_board_catches_what_names_missed():
    match = index().match_board("greenhouse", "WelchsInc")
    assert (match.tracked.name, match.why) == ("Welch's", "same greenhouse board, 'WelchsInc'")
    assert index().match_board("greenhouse", "wehrtyou").tracked.name == "Hudson River Trading"
    assert index().match_board("lever", "summit") is None


def test_active_list_membership():
    assert index().match(candidate("Summit")).tracked.listed
    assert not index().match(candidate("Welch's")).tracked.listed
    assert TrackedIndex(COMPANIES).match(candidate("Welch's")).tracked.listed  # no list: everything is scraped


def test_load_reads_the_csv_and_the_configured_list(tmp_path, monkeypatch):
    csv_path = tmp_path / "companies.csv"
    csv_path.write_bytes(b"Name,Link,ClassName\r\nAcme,https://jobs.lever.co/acme,@lever\r\n"
                         b"Bolt,https://jobs.ashbyhq.com/bolt,@ashby\n")
    lists = tmp_path / "lists"
    lists.mkdir()
    (lists / "civil.json").write_text(json.dumps({"companies": ["Acme"]}))
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"COMPANY_LIST": str(lists / "civil.json")}))
    tracked = TrackedIndex.load(csv_path, config)
    assert tracked.match(candidate("Acme")).tracked.listed
    assert not tracked.match(candidate("Bolt")).tracked.listed
