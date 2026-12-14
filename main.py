"""Entry point: scrape companies, persist results, and send internship email alerts."""
from __future__ import annotations

import argparse
import html
import csv
import json
import logging
import os
import smtplib
import sys
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

import pytz

from dustpan import branding
from dustpan import alerts
from dustpan.config import load_company_list_setting, load_config, load_email_config, sender_configured
from dustpan.lists import scrape_scope
from dustpan.scraping import ScrapeManager, load_company_data
from dustpan.utils import is_full_time, is_internship, update_icons

logger = logging.getLogger(__name__)

# ── Email ─────────────────────────────────────────────────────────────────────

def _format_email_html(message: Dict[str, Any], filter_fn: Callable[[str], bool], heading: str) -> str:
    """Build an HTML email body, keeping only jobs that satisfy *filter_fn*."""
    try:
        with open("icons.json", "r", encoding="utf-8") as f:
            icons = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        icons = {}

    lines = [f'<h1 style="font-family: monospace;">{heading}</h1>']
    lines.append('<hr style="margin-top: 30px; margin-bottom: 20px;">')

    for company, jobs_data in message.get("companies", {}).items():
        filtered = [job for job in jobs_data["jobs"] if filter_fn(job["title"])]
        if not filtered:
            continue

        icon_url = icons.get(company, "")
        if not isinstance(icon_url, str):
            icon_url = icon_url.get("email", "")

        icon_html = (
            f'<img src="{icon_url}" alt="{company} logo" height="24" '
            f'style="vertical-align:middle; margin-right:6px;">'
            if icon_url
            else ""
        )

        lines.append('<div style="margin-bottom: 30px;">')
        lines.append(
            f'<h2 style="margin-bottom: 5px; font-family: monospace;">'
            f'{icon_html} {company}</h2>'
        )
        lines.append("<ul style='margin-top: 5px;'>")
        for job in filtered:
            title = job["title"].strip().replace("\n", " ")
            if job.get("url"):
                title = (
                    f'<a href="{html.escape(job["url"])}" target="_blank" '
                    f'style="color: inherit;">{title}</a>'
                )
            location = (
                f" <span style='color: #6b7280;'>· {html.escape(job['location'])}</span>"
                if job.get("location")
                else ""
            )
            lines.append(f"<li style='margin-bottom: 4px; font-family: monospace;'>{title}{location}</li>")
        lines.append("</ul>")
        lines.append(
            f'<p><strong>🔗 <a style="font-family: monospace;" '
            f'href="{jobs_data["link"]}" target="_blank">Apply Here</a></strong></p>'
        )
        lines.append("</div>")
        lines.append('<hr style="margin-top: 20px; margin-bottom: 20px;">')

    lines.append(branding.footer_html())
    return "\n".join(lines)


def format_message_html(message: Dict[str, Any]) -> str:
    """Return the HTML body for the internship-alert email.

    Only postings that pass :func:`dustpan.alerts.select` appear: internships in
    the field, for a season still ahead, somewhere ``locations.json`` covers.
    """
    return alerts.format_message(message)


def format_message_html_fulltime(message: Dict[str, Any]) -> str:
    """Return the HTML body for the full-time-role alert email."""
    return _format_email_html(message, is_full_time, branding.FULLTIME_HEADING)


# Top-level storage.json key holding the day's first alert of each kind, which
# later alerts that day reply to (see _send_email_impl).
THREADS_KEY = "email_threads"
EASTERN = pytz.timezone("US/Eastern")


def _send_email_impl(
    message: Dict[str, Any],
    subject: str,
    bcc: List[str],
    format_fn: Callable[[Dict[str, Any]], str],
    test: bool,
    email_cfg: Dict[str, Any],
    threads: Optional[Dict[str, Any]] = None,
    kind: str = "",
    to: Optional[str] = None,
) -> None:
    """Build and send an email via Gmail SMTP.

    With *threads* (the ``email_threads`` entry of storage.json), the email
    replies to the first *kind* alert sent today, so Gmail keeps the day's
    alerts in one conversation; Gmail threads on a matching subject plus a
    References header naming a message already in the conversation. When it is
    the day's first, it is recorded in *threads* once sent.

    With *to*, the email goes there instead of to "to" (a test send still goes
    to "to").
    """
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = email_cfg["from"]
    msg["To"] = email_cfg["to"] if test or not to else to
    if not test and bcc:
        msg["Bcc"] = ", ".join(bcc)

    today = datetime.now(EASTERN).date().isoformat()
    first = (threads or {}).get(kind)
    replying = bool(first) and first.get("date") == today
    msg["Message-ID"] = make_msgid(domain=branding.MESSAGE_ID_DOMAIN)
    if replying:
        msg["In-Reply-To"] = first["message_id"]
        msg["References"] = first["message_id"]

    msg.set_content("This email contains HTML. Please view it in an HTML-compatible client.")
    msg.add_alternative(format_fn(message), subtype="html")

    password = os.environ["GMAIL_APP_PASSWORD"]
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(email_cfg["login"], password)
        smtp.send_message(msg)

    if threads is not None and not replying:
        threads[kind] = {"date": today, "message_id": msg["Message-ID"]}


def send_email(message: Dict[str, Any], test: bool = False, threads: Optional[Dict[str, Any]] = None) -> None:
    """Send the internship-alert email via Gmail SMTP, threaded per day when *threads* is given."""
    email_cfg = load_email_config()
    _send_email_impl(
        message,
        subject=branding.INTERNSHIP_SUBJECT,
        bcc=email_cfg["internship_bcc"],
        format_fn=format_message_html,
        test=test,
        email_cfg=email_cfg,
        threads=threads,
        kind="internship",
    )


def send_email_all(message: Dict[str, Any], test: bool = False, threads: Optional[Dict[str, Any]] = None) -> None:
    """Send every new internship, from every company scraped, to ``all_internships_bcc``.

    They're addressed in To, not Bcc: Gmail sent the first one, with no To
    header, to spam. Everyone on the list sees the others' addresses. "to"
    isn't sent a copy; it gets the usual alert.
    """
    email_cfg = load_email_config()
    _send_email_impl(
        message,
        subject=branding.INTERNSHIP_SUBJECT,
        bcc=[],
        to=", ".join(email_cfg["all_internships_bcc"]),
        format_fn=format_message_html,
        test=test,
        email_cfg=email_cfg,
        threads=threads,
        kind="internship_all",
    )


def send_email_fulltime(
    message: Dict[str, Any], test: bool = False, threads: Optional[Dict[str, Any]] = None
) -> None:
    """Send the full-time-role alert email via Gmail SMTP, threaded per day when *threads* is given."""
    email_cfg = load_email_config()
    _send_email_impl(
        message,
        subject=branding.FULLTIME_SUBJECT,
        bcc=email_cfg["fulltime_bcc"],
        format_fn=format_message_html_fulltime,
        test=test,
        email_cfg=email_cfg,
        threads=threads,
        kind="fulltime",
    )


def has_internships(message: dict) -> bool:
    """Return True if *message* holds any posting the alert email would show.

    That is narrower than "an internship title": the posting must also be in
    the field, for a season still ahead and in a covered location
    (:func:`dustpan.alerts.select`), so a run that only found accounting interns
    or rural postings sends nothing.

    Args:
        message: Same structured dict as accepted by :func:`send_email`.
    """
    return bool(alerts.select(message))


def only_companies(message: dict, names: Set[str]) -> dict:
    """Return *message* keeping only the companies in *names*."""
    return {**message, "companies": {c: v for c, v in message.get("companies", {}).items() if c in names}}


def has_full_time_roles(message: dict) -> bool:
    """Return True if any job in *message* is a full-time (non-internship) role."""
    return any(
        is_full_time(job["title"])
        for company_data in message.get("companies", {}).values()
        for job in company_data.get("jobs", [])
    )


# ── Dry run ───────────────────────────────────────────────────────────────────

PREVIEW_PATH = Path("out") / "preview.html"
# What each company's board held and what the filters kept, from a dry run's scrape.
REPORT_PATH = Path("out") / "scrape-report.md"
# Every internship the dry run read and what the filters decided about it, with the reason.
DECISIONS_PATH = Path("out") / "scrape-decisions.csv"
DATA_PATH = Path("out") / "scrape-data.json"


def open_postings(data: Dict[str, Any], companies) -> Dict[str, Any]:
    """Return every posting in storage *data* that is still open, shaped like ``new_jobs``.

    A dry run on a seeding storage file has nothing "new" (seeding records the
    backlog silently), so its preview shows what is open instead.
    """
    from dustpan.utils import board_link

    message: Dict[str, Any] = {"companies": {}}
    for company in companies:
        jobs = [j for j in data.get("companies", {}).get(company.name, [])
                if isinstance(j, dict) and "closed" not in j]
        if jobs:
            message["companies"][company.name] = {"jobs": jobs, "link": board_link(company.link)}
    return message


def write_preview(message: Dict[str, Any], note: str = "", path: Path = PREVIEW_PATH) -> Path:
    """Write the alert email for *message* to *path* as a page to open in a browser; send nothing."""
    body = format_message_html(message)
    banner = (f'<p style="font-family: monospace; background: #fff3cd; padding: 8px;">{html.escape(note)}</p>'
              if note else "")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(branding.INTERNSHIP_SUBJECT)}'
        f"</title></head><body>{banner}{body}</body></html>",
        encoding="utf-8",
    )
    return path


def send_test(message: Dict[str, Any], address: str) -> None:
    """Email the preview of *message* to *address* alone, marked as a test.

    ``EMAIL.to`` and the BCC lists are not used, and the day's alert thread is
    left alone, so a test can't reach the person the alerts are for.
    """
    email_cfg = load_email_config()
    if not sender_configured(email_cfg):
        raise SystemExit("Set the EMAIL_FROM and EMAIL_LOGIN environment variables before sending a test (see SETUP.md).")
    _send_email_impl(
        message,
        subject=f"[TEST] {branding.INTERNSHIP_SUBJECT}",
        bcc=[],
        to=address,
        format_fn=format_message_html,
        test=False,
        email_cfg=email_cfg,
    )
    print(f"Test email sent to {address} only.")


def dry_run(fixture: Optional[str] = None, send_test_to: Optional[str] = None) -> Path:
    """Scrape (or read *fixture*), build the alert email and write it to ``out/preview.html``.

    ``storage.json`` is not written and nothing goes to ``EMAIL.to``. With
    *send_test_to*, the preview is also emailed to that one address. *fixture*
    is a JSON file shaped like a run's new jobs:
    ``{"companies": {name: {"jobs": [...], "link": ...}}}``.
    """
    path, message = _dry_run_preview(fixture)
    if send_test_to:
        send_test(message, send_test_to)
    return path


def _dry_run_preview(fixture: Optional[str] = None):
    """Write the preview and return ``(path, message)``."""
    if fixture:
        message = json.loads(Path(fixture).read_text(encoding="utf-8"))
        path = write_preview(message, f"Dry run from fixture {fixture}: nothing was scraped or sent.")
        print(f"Dry run: wrote {path} from {fixture}. Nothing sent.")
        return path, message
    manager = ScrapeManager()
    companies, _ = scrape_scope(load_company_data(), load_company_list_setting(), everything=False)
    if not companies:
        print("No companies selected — check COMPANY_LIST in config.json.")
        return write_preview({"companies": {}}, "Dry run: no companies selected."), {"companies": {}}
    result = manager.scrape_companies(companies=companies)
    new_jobs = result["new_jobs"]
    if new_jobs.get("companies"):
        note = "Dry run: these postings are new since storage.json was last saved. Nothing was sent or saved."
        message = new_jobs
    else:
        note = ("Dry run: nothing is new against storage.json (a seeding run records the backlog silently), "
                "so this shows every posting open right now. Nothing was sent or saved.")
        message = open_postings(result["data"], companies)
    path = write_preview(message, note)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(alerts.scrape_report(result["data"], companies), encoding="utf-8")
    with open(DECISIONS_PATH, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(alerts.DECISION_COLUMNS)
        writer.writerows(alerts.decisions(result["data"], companies))
    # What the scrape read, in storage.json's shape, so filter changes can be tried without scraping again.
    DATA_PATH.write_text(json.dumps(result["data"], ensure_ascii=False), encoding="utf-8")
    print(f"Dry run: wrote {path}, {REPORT_PATH} and {DECISIONS_PATH}. Nothing sent, storage.json untouched.")
    return path, message


# ── Main ──────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scrape the company list, save what is new and email it.")
    parser.add_argument("--dry-run", action="store_true",
                        help="scrape, write the email to out/preview.html, send and save nothing")
    parser.add_argument("--fixture", metavar="JSON",
                        help="with --dry-run: build the preview from this file instead of scraping")
    parser.add_argument("--send-test", metavar="ADDRESS",
                        help="with --dry-run: also email the preview to this one address (never to EMAIL.to)")
    return parser


def main(argv: Optional[List[str]] = None) -> None:
    """Run the full scrape → store → alert pipeline (or, with ``--dry-run``, only preview it)."""
    args = build_parser().parse_args(argv or [])
    load_config()
    if args.send_test and not args.dry_run:
        raise SystemExit("--send-test only works together with --dry-run.")
    if args.dry_run or args.fixture:
        dry_run(args.fixture, args.send_test)
        return
    manager = ScrapeManager()
    email_cfg = load_email_config()
    everyone = bool(email_cfg["all_internships_bcc"])
    companies, listed = scrape_scope(load_company_data(), load_company_list_setting(), everything=everyone)
    if not companies:
        print("No companies selected — check COMPANY_LIST in config.json.")
        return
    listed_names = {c.name for c in listed}
    # Companies scraped only for all_internships_bcc start out quiet: their
    # boards' current postings are recorded, not emailed as new.
    result = manager.scrape_companies(
        companies=companies, unlisted={c.name for c in companies} - listed_names)
    data = result["data"]
    storage = Path("storage.json")

    new_jobs = result["new_jobs"]
    listed_jobs = only_companies(new_jobs, listed_names)
    recipient = email_cfg.get("to")
    recipient_configured = (
        isinstance(recipient, str)
        and bool(recipient.strip())
        and not recipient.strip().startswith("REPLACE_ME")
    )
    if has_internships(listed_jobs) and (not sender_configured(email_cfg) or not recipient_configured):
        # Stop before saving: once storage.json records these postings they are
        # never "new" again, so an alert that cannot be sent would be lost.
        raise SystemExit(
            "Email settings are missing, so the alert for this run's new internships cannot be sent. "
            "Set EMAIL_FROM, EMAIL_LOGIN, and EMAIL_TO (see SETUP.md) and run again; "
            "storage.json was left untouched so nothing is lost."
        )

    storage.write_text(json.dumps(data, indent=2), encoding="utf-8")

    if new_jobs.get("companies"):
        update_icons(companies=companies)
        threads = data.setdefault(THREADS_KEY, {})
        # The usual alerts cover the company list only, as before.
        if has_internships(listed_jobs):
            send_email(listed_jobs, test=False, threads=threads)
        else:
            print("Scrape complete: no new internship/co-op positions found.")
        if everyone and has_internships(new_jobs):
            # A failure here mustn't fail the run: the retry job would scrape
            # again and send the alerts above a second time.
            try:
                send_email_all(new_jobs, test=False, threads=threads)
            except Exception as e:
                logger.error("All-internships email failed: %s", e)
                print(f"All-internships email failed: {e}")
        if not email_cfg["fulltime_enabled"]:
            print("Full-time emails are disabled in config; skipping.")
        elif has_full_time_roles(listed_jobs):
            send_email_fulltime(listed_jobs, test=False, threads=threads)
        else:
            print("Scrape complete: no new full-time positions found.")
        # Saved again so the next run can reply to today's first alert.
        storage.write_text(json.dumps(data, indent=2), encoding="utf-8")
    else:
        print("Scrape complete: no new positions found.")


if __name__ == "__main__":
    main(sys.argv[1:])
