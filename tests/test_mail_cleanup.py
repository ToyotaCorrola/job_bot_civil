"""Tests for dustpan/mail_cleanup.py."""
from dustpan.mail_cleanup import INTERNSHIP_SUBJECT, is_bot_internship_alert

BOT = "bot@example.com"


def _headers(from_: str, subject: str) -> bytes:
    from email.header import Header
    encoded = Header(subject, "utf-8").encode()
    return f"From: {from_}\r\nSubject: {encoded}\r\n\r\n".encode()


def test_matches_bot_internship_alert():
    assert is_bot_internship_alert(_headers(BOT, INTERNSHIP_SUBJECT), BOT)


def test_matches_display_name_and_case():
    assert is_bot_internship_alert(_headers(f"Bot <{BOT.upper()}>", INTERNSHIP_SUBJECT), BOT)


def test_rejects_other_sender():
    assert not is_bot_internship_alert(_headers("someone@gmail.com", INTERNSHIP_SUBJECT), BOT)


def test_rejects_fulltime_alert():
    assert not is_bot_internship_alert(_headers(BOT, "💼 New Full-Time Role Alerts!"), BOT)


def test_rejects_reply_and_forward():
    assert not is_bot_internship_alert(_headers(BOT, "Re: " + INTERNSHIP_SUBJECT), BOT)
    assert not is_bot_internship_alert(_headers(BOT, "Fwd: " + INTERNSHIP_SUBJECT), BOT)


def test_rejects_other_email_from_self():
    assert not is_bot_internship_alert(_headers(BOT, "Internship notes"), BOT)
