"""Configuration loader for dustpan."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"
PLACEHOLDER_ADDRESS = "REPLACE_ME"
EMAIL_ENV_VARS = {
    "from": "EMAIL_FROM",
    "to": "EMAIL_TO",
    "login": "EMAIL_LOGIN",
}

# Fallback email settings used when config.json omits an "EMAIL" key (or a field
# within it). Email addresses default to placeholders until their environment
# variables are set; BCC lists default to empty so the email only goes to "to".
# ``all_internships_bcc`` get a separate email listing every new internship at
# every company in companies.csv, not just those in COMPANY_LIST; while it names
# anyone, the bot scrapes every company (see dustpan.lists.scrape_scope).
DEFAULT_EMAIL_CONFIG: Dict[str, Any] = {
    "from": PLACEHOLDER_ADDRESS,
    "to": PLACEHOLDER_ADDRESS,
    "login": PLACEHOLDER_ADDRESS,
    "internship_bcc_enabled": True,
    "internship_bcc": [],
    "all_internships_bcc": [],
    "fulltime_enabled": False,
    "fulltime_bcc": [],
}


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> Dict[str, Any]:
    """Load JSON configuration from *path*."""
    path = Path(path)
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_company_list_setting(path: Path | str = DEFAULT_CONFIG_PATH) -> str | None:
    """Return the ``COMPANY_LIST`` setting, or ``None`` to scrape everything.

    The value is a reference to a file in ``lists/`` — a bare stem
    (``"civil"``), a file name, or a path. An empty string, ``null``, or a
    missing key all mean "scrape every company in ``companies.csv``".
    """
    value = load_config(path).get("COMPANY_LIST")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def load_email_config(path: Path | str = DEFAULT_CONFIG_PATH) -> Dict[str, Any]:
    """Return email settings from the ``EMAIL`` section, filled with defaults.

    Missing fields fall back to :data:`DEFAULT_EMAIL_CONFIG`. ``internship_bcc``,
    ``all_internships_bcc`` and ``fulltime_bcc`` may be given as a list of
    addresses or a single comma-separated string.
    """
    email = {**DEFAULT_EMAIL_CONFIG, **load_config(path).get("EMAIL", {})}
    for key, env_var in EMAIL_ENV_VARS.items():
        if env_var in os.environ:
            email[key] = os.environ[env_var].strip()
    for key in ("internship_bcc", "all_internships_bcc", "fulltime_bcc"):
        value = email[key]
        if isinstance(value, str):
            email[key] = [addr.strip() for addr in value.split(",") if addr.strip()]
    # When disabled, keep the saved addresses in config but don't BCC them, so the
    # internship email only reaches "to". Flip the flag back to re-enable them.
    if not email["internship_bcc_enabled"]:
        email["internship_bcc"] = []
    return email



def sender_configured(email_cfg: Dict[str, Any]) -> bool:
    """Return True once ``from`` and ``login`` are set to non-placeholder values."""
    for key in ("from", "login"):
        value = email_cfg.get(key)
        if not isinstance(value, str):
            return False
        value = value.strip()
        if not value or value.startswith(PLACEHOLDER_ADDRESS):
            return False
    return True
