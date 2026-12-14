"""Tests for dustpan/standing.py."""
import pytest

from dustpan.standing import UNDERCLASS, UPPERCLASS, standing


@pytest.mark.parametrize("text", [
    "Open to freshmen and sophomores.",
    "We welcome first-year and second-year students.",
    "Ideal for a rising sophomore interested in water.",
    "All class years are encouraged to apply.",
    "Students of any year may apply.",
    "Open to undergraduate students at any level.",
    "This exploratory program introduces students to the industry.",
    "Join our Discovery Program for early talent.",
    "An early insight program for engineering students.",
    "Sophomores, juniors and seniors are encouraged to apply.",
    "Expected graduation between December 2028 and June 2030.",
])
def test_underclass_friendly(text):
    label, line = standing("Civil Engineering Intern", text)
    assert label == UNDERCLASS
    assert line


@pytest.mark.parametrize("text", [
    "Open to rising juniors and seniors pursuing a BS in Civil Engineering.",
    "Must be a rising senior.",
    "Applicants should be a junior or senior in an ABET program.",
    "Must have completed your junior year by the start date.",
    "Must have completed junior year.",
    "Must have completed your sophomore year by June 2027.",
    "Junior standing required.",
    "Senior standing preferred.",
    "Candidates graduating in 2027 or 2028 preferred.",
    "You are in your final year of study.",
    "Students in their penultimate year.",
    "Completion of at least two years of an engineering program.",
])
def test_upperclass_only(text):
    label, line = standing("Civil Engineering Intern", text)
    assert label == UPPERCLASS
    assert line


@pytest.mark.parametrize("text", [
    "This program is not limited to rising seniors; all majors may apply.",
    "You do not need junior or senior standing.",
    "No experience needed.",
    "You will support the first year of the bridge rehabilitation.",
    "Work with senior engineers and junior staff on site.",
    "",
])
def test_says_neither(text):
    assert standing("Civil Engineering Intern", text) == ("", "")


def test_title_decides_before_description():
    assert standing("Freshman/Sophomore Discovery Internship", "Juniors or seniors preferred.")[0] == UNDERCLASS
    assert standing("Rising Senior Internship", "")[0] == UPPERCLASS


def test_junior_engineer_title_is_not_class_standing():
    assert standing("Junior Engineer Intern") == ("", "")


def test_line_is_the_sentence_that_decided():
    _, line = standing("Intern", "We build bridges. Junior standing required. Apply by March.")
    assert line == "Junior standing required."


def test_graduation_year_is_configurable():
    text = "Candidates graduating in 2027 or 2028 preferred."
    assert standing("Intern", text, graduation_year=2028)[0] == UNDERCLASS
