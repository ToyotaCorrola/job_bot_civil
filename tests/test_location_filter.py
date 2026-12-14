"""Tests for dustpan/location_filter.py and the shipped locations.json."""
import pytest

from dustpan import location_filter
from dustpan.location_filter import IN_SCOPE, OUT_OF_SCOPE, REMOTE, UNKNOWN, LocationFilter, check
from dustpan.site.places import Gazetteer


@pytest.mark.parametrize("text, tier, metro", [
    ("New York, NY", 1, "New York City"),
    ("Empire State Building, New York, New York", 1, "New York City"),
    ("Hauppauge, NY", 1, "New York City"),
    ("Long Island City, NY", 1, "New York City"),
    ("Brooklyn", 1, "New York City"),
    ("New York", 1, "New York City"),
    ("White Plains, New York", 1, "New York City"),
    ("Stamford, CT", 1, "New York City"),
    ("Parsippany, NJ", 1, "New Jersey"),
    ("Newark NJ", 1, "New Jersey"),
    ("Mount Laurel, NJ", 1, "New Jersey"),
    ("Boston, MA", 1, "Boston"),
    ("Waltham, Massachusetts", 1, "Boston"),
    ("Washington, DC", 1, "Washington DC"),
    ("Tysons, VA", 1, "Washington DC"),
    ("Bethesda, Maryland", 1, "Washington DC"),
    ("Baltimore, MD", 1, "Washington DC"),
    ("Oakland, CA", 1, "San Francisco Bay Area"),
    ("Sacramento, California", 1, "San Francisco Bay Area"),
    ("US-CA-Irvine", 1, "Los Angeles"),
    ("San Diego, CA", 1, "Los Angeles"),
    ("Philadelphia, PA", 2, "Philadelphia"),
    ("Chicago, Illinois", 2, "Chicago"),
    ("Franklin, Tennessee", 2, "Nashville"),
    ("Harrisburg, Pennsylvania", 3, "Harrisburg and Lehigh Valley"),
    ("Albany, NY", 3, "Albany"),
])
def test_in_scope(text, tier, metro):
    verdict = check(text)
    assert (verdict.status, verdict.tier, verdict.metro) == (IN_SCOPE, tier, metro), verdict.reason


@pytest.mark.parametrize("text", [
    "Watertown, NY",      # rural upstate New York
    "Ithaca, NY",
    "Billings, MT",
    "Bozeman, Montana",
    "Waco, Texas",
    "Rapid City, SD",
    "Wyoming",            # a state with no accepted metro
    "London, United Kingdom",
    "Toronto, Canada",
    "Bengaluru, India",
])
def test_out_of_scope(text):
    assert check(text).status == OUT_OF_SCOPE


@pytest.mark.parametrize("text", ["Remote", "Remote - US", "United States (Remote)"])
def test_remote(text):
    assert check(text).status == REMOTE


@pytest.mark.parametrize("text", ["Multiple Locations", "2 Locations", "Various", "", None, "United States", "California"])
def test_unknown(text):
    assert check(text).status == UNKNOWN


def test_several_places_keeps_the_in_scope_one():
    verdict = check("New York, NY; Boston, MA")
    assert (verdict.status, verdict.tier) == (IN_SCOPE, 1)
    verdict = check("Omaha, NE; Billings, MT; Newark, NJ")
    assert (verdict.status, verdict.tier, verdict.place) == (IN_SCOPE, 1, "Newark, NJ")
    # The best tier wins, wherever it is written.
    assert check("Albany, NY; Chicago, IL").metro == "Chicago"


def test_all_places_out_of_scope():
    assert check("Billings, MT; Rapid City, SD").status == OUT_OF_SCOPE


def test_suburbs_come_from_distance_not_a_list():
    verdict = check("Acworth, Georgia")
    assert (verdict.tier, verdict.metro) == (2, "Atlanta")
    assert "miles from Atlanta" in verdict.reason


def test_home_marks_new_york_and_new_jersey():
    assert check("Newark, NJ").home and check("Queens, NY").home
    assert not check("Boston, MA").home


@pytest.mark.parametrize("text, place", [
    ("NY - White Plains", "White Plains, NY"),
    ("Field Office - Newark, NJ (Hybrid)", "Newark, NJ"),
    ("BOSTON, MA", "Boston, MA"),
    ("Parsippany, NJ +2", "Parsippany, NJ"),
])
def test_board_styles(text, place):
    assert check(text).place == place


class TestPolicy:
    FLT = location_filter.default_filter()

    def test_defaults_keep_everything_but_out_of_scope(self):
        assert self.FLT.keep(check("New York, NY"))
        assert self.FLT.keep(check("Albany, NY"))
        assert self.FLT.keep(check("Remote"))
        assert self.FLT.keep(check("Multiple Locations"))
        assert not self.FLT.keep(check("Billings, MT"))

    def test_policy_narrows(self):
        policy = {"tiers": [1], "allow_remote": False, "allow_unknown": False}
        assert self.FLT.keep(check("New York, NY"), policy)
        assert not self.FLT.keep(check("Chicago, IL"), policy)
        assert not self.FLT.keep(check("Remote"), policy)
        assert not self.FLT.keep(check("Multiple Locations"), policy)

    def test_out_of_scope_can_be_kept(self):
        assert self.FLT.keep(check("Billings, MT"), {"drop_out_of_scope": False})

    def test_load_policy_fills_defaults(self):
        assert location_filter.load_policy({"LOCATION_POLICY": {"tiers": [1]}}) == {
            "tiers": [1], "allow_remote": True, "allow_unknown": True, "drop_out_of_scope": True}
        assert location_filter.load_policy({})["tiers"] == [1, 2, 3]


def test_small_config():
    """The three ways a metro accepts a town: its list, a radius, a whole state."""
    gaz = Gazetteer({"NY": {"new york": [871, 217], "yonkers": [872, 213], "buffalo": [790, 180]},
                     "RI": {"westerly": [905, 200]}})
    flt = LocationFilter({"metros": [
        {"name": "NYC", "tier": 1, "centers": [["NY", "New York", 20]], "towns": {"NY": ["Long Island City"]}},
        {"name": "Rhode Island", "tier": 2, "states": ["RI"]},
    ]}, gaz)
    assert flt.check("Long Island City, NY").metro == "NYC"
    assert flt.check("Yonkers, NY").metro == "NYC"
    assert flt.check("Buffalo, NY").status == OUT_OF_SCOPE
    assert flt.check("Westerly, RI").tier == 2


def test_cli(capsys):
    assert location_filter.main(["Hauppauge, NY", "Billings, MT"]) == 0
    out = capsys.readouterr().out
    assert "in_scope tier 1 (New York City) -> kept" in out
    assert "out_of_scope -> dropped" in out
    assert location_filter.main([]) == 2


@pytest.mark.parametrize("text, tier, place", [
    ("Location QUEENS", 1, "New York, NY"),
    ("White Plains", 1, "White Plains, NY"),
    ("Albany", 3, "Albany, NY"),
    ("US | NY | New York - 322 Eighth Avenue", 1, "New York, NY"),
    ("US | IL | Chicago - 200 South Wacker Drive", 2, "Chicago, IL"),
    ("US.FL.Orlando.482 S Keller Rd", 2, "Orlando, FL"),
    ("US.NV.Henderson", 2, "Henderson, NV"),
    ("Houston, US-TX, United States", 2, "Houston, TX"),
    ("Westwood-MA", 1, "Westwood, MA"),
    ("Washington DC, USA", 1, "Washington, DC"),
    ("Berlin-CT", 1, "Berlin, CT"),
])
def test_more_board_styles(text, tier, place):
    verdict = check(text)
    assert (verdict.status, verdict.tier, verdict.place) == (IN_SCOPE, tier, place), verdict.reason


def test_a_bare_town_named_in_two_states_stays_unknown():
    assert check("Richmond").status == UNKNOWN
    assert check("Marcy").status == UNKNOWN


def test_a_barred_place_abroad_is_out_of_scope():
    assert check("CA | ON | Toronto - 3381 Steeles Avenue East").status == OUT_OF_SCOPE


def test_a_county_cannot_be_placed():
    verdict = check("Southern Santa Clara County, CA")
    assert verdict.status == UNKNOWN and "county" in verdict.reason


def test_twin_towns_share_their_state():
    verdict = check("Minneapolis/St Paul, MN")
    assert (verdict.status, verdict.metro) == (IN_SCOPE, "Minneapolis-St. Paul")


def test_a_place_abroad_with_unnamed_others_is_out_of_scope():
    assert check("Birmingham, United Kingdom +3").status == OUT_OF_SCOPE
    assert check("Toronto, ON, Canada +1").status == OUT_OF_SCOPE
    # A US town the map does not cover might still have an in-scope sibling.
    assert check("College Station, TX +2").status == UNKNOWN


def test_new_york_neighbourhoods_and_all_boroughs():
    assert check("Whitestone, NY +1").tier == 1
    assert check("Location NYC-ALL BOROS").tier == 1


@pytest.mark.parametrize("text, metro", [
    ("Greater Los Angeles Area, CA", "Los Angeles"), ("\U0001f50d Denver, CO", "Denver"),
    ("Saint Louis Park, Minnesota", "Minneapolis-St. Paul"), ("Winston Salem, NC", "Greensboro and Winston-Salem"),
    ("Detroit Metro, MI", "Detroit"), ("US.FL.Tampa-H Frank", "Tampa"), ("New York NY", "New York City"),
    ("Acton, MA", "Boston"), ("East Elmhurst, NY", "New York City"), ("Worcester, PA", "Philadelphia"),
    ("Aurora IL Brighton MI Cottage Grove MN Denver CO", "Chicago"),
])
def test_other_spellings_of_a_town(text, metro):
    verdict = check(text)
    assert (verdict.status, verdict.metro) == (IN_SCOPE, metro), verdict.reason


@pytest.mark.parametrize("text", ["Florida, FL", "Massachusetts, MA", "Nationwide, CA", "Field Assignment, KS"])
def test_a_word_that_is_not_a_town_leaves_only_the_state(text):
    # Kansas has a tier-3 metro, so even "Field Assignment, KS" is undecided rather than rural.
    assert check(text).status == UNKNOWN


def test_a_real_small_town_is_still_out_of_scope():
    assert check("Elko, NV").status == OUT_OF_SCOPE
    assert check("Clarion, PA").status == OUT_OF_SCOPE
