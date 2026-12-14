"""Tests for dustpan/discovery/sources.py — the two hand-kept seed files."""
from dustpan.discovery.run import default_sources
from dustpan.discovery.sources import Candidate, EnrSeedFile, SeedFile, candidate_key, gather, parse_rank

ENR_HEADER = "name,website,enr_list,rank,hq,offices\n"


def test_seed_file(tmp_path):
    seeds = tmp_path / "seeds.txt"
    seeds.write_text("# Name,website\n\nAcme,https://acme.com\n\"Bolt, Inc.\",bolt.dev\nNoSite\n", encoding="utf-8")
    found = SeedFile(seeds).candidates()
    assert [(c.name, c.website, c.source) for c in found] == [
        ("Acme", "https://acme.com", "seeds"), ("Bolt, Inc.", "bolt.dev", "seeds"), ("NoSite", "", "seeds")]
    assert (found[0].enr_list, found[0].rank, found[0].hq, found[0].offices) == ("", None, "", [])
    assert SeedFile(tmp_path / "missing.txt").candidates() == []


class TestEnrSeedFile:
    def write(self, tmp_path, rows):
        path = tmp_path / "enr-seeds.csv"
        path.write_text(ENR_HEADER + rows, encoding="utf-8")
        return EnrSeedFile(path)

    def test_missing_file_has_no_candidates(self, tmp_path):
        assert EnrSeedFile(tmp_path / "enr-seeds.csv").candidates() == []

    def test_header_alone_has_no_candidates(self, tmp_path):
        assert self.write(tmp_path, "").candidates() == []

    def test_reads_every_column(self, tmp_path):
        source = self.write(tmp_path, '"Acme Engineers, Inc.",https://acme.com,Top 500 Design Firms,12,'
                                      '"New York, NY",New York City | Boston|\n')
        [acme] = source.candidates()
        assert acme == Candidate(name="Acme Engineers, Inc.", website="https://acme.com", source="enr",
                                 enr_list="Top 500 Design Firms", rank=12, hq="New York, NY",
                                 offices=["New York City", "Boston"])

    def test_blank_rank_is_unranked_and_sorts_last(self, tmp_path):
        source = self.write(tmp_path, "Unranked Co,https://unranked.example,Top 400 Contractors,,,\n"
                                      "Second,https://second.example,Top 400 Contractors,2,,\n"
                                      "Also Unranked,https://also.example,,,,\n"
                                      "First,https://first.example,Top 400 Contractors,1,,\n")
        found = source.candidates()
        assert [(c.name, c.rank) for c in found] == [
            ("First", 1), ("Second", 2), ("Unranked Co", None), ("Also Unranked", None)]  # file order within a tie

    def test_unreadable_rank_is_unranked(self, tmp_path):
        [acme] = self.write(tmp_path, "Acme,https://acme.com,Top 500 Design Firms,n/a,,\n").candidates()
        assert acme.rank is None

    def test_skips_comments_blank_lines_and_nameless_rows(self, tmp_path):
        path = tmp_path / "enr-seeds.csv"
        path.write_text("# copied by hand from the published lists\n" + ENR_HEADER
                        + "\n# a note\n,https://nameless.example,,,,\nAcme,acme.com\n", encoding="utf-8")
        found = EnrSeedFile(path).candidates()
        assert [(c.name, c.website, c.offices) for c in found] == [("Acme", "acme.com", [])]  # short row: blanks


def test_parse_rank():
    assert [parse_rank(text) for text in ("12", " 7 ", "#3", "", "n/a", "12a")] == [12, 7, 3, None, None, None]


def test_gather_merges_a_company_listed_in_both_files(tmp_path):
    (tmp_path / "enr-seeds.csv").write_text(
        ENR_HEADER + "Acme,http://acme.com,Top 500 Design Firms,40,,\nBolt,https://bolt.dev,Top 500 Design Firms,7,,\n",
        encoding="utf-8")
    (tmp_path / "seeds.txt").write_text("ACME,https://www.acme.com/about\nZed,https://zed.io\nBolt,\n", encoding="utf-8")
    # Same company by candidate_key (its domain), whatever the spelling or page.
    assert candidate_key("ACME", "https://www.acme.com/about") == candidate_key("Acme", "http://acme.com") == "acme.com"
    found = gather(default_sources(tmp_path))
    # Ranked firms first, best rank first, then the plain seeds.
    assert [c.name for c in found] == ["Bolt", "Acme", "Zed"]
    by_name = {c.name: c for c in found}
    assert by_name["Acme"].source == "enr+seeds"  # same domain
    assert by_name["Bolt"].source == "enr+seeds"  # same name
    assert by_name["Zed"].source == "seeds"
    # The ranking file's record is the one kept: it says more.
    assert (by_name["Acme"].website, by_name["Acme"].rank) == ("http://acme.com", 40)


def test_default_sources_read_the_two_seed_files_ranked_list_first(tmp_path):
    sources = default_sources(tmp_path)
    assert [(s.name, s.path.name) for s in sources] == [("enr", "enr-seeds.csv"), ("seeds", "seeds.txt")]
    assert gather(sources) == []  # neither file exists yet
