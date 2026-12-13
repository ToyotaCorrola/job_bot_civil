# Decisions

Short notes on choices made while turning the robotics scraper into phlux-civil, so they can be revisited.

## Vocabulary

- **Sectors** (`industries.csv`): `civil_design`, `structural`, `water_env`, `geotech_materials`, `transportation`, `construction`, `cm_program_mgmt`, `public_agency`, `federal`, `utility`, `developer_owner`, `aec_software`, `manufacturer`.
- **Tiers** (`industries.csv`): `top` (national or global leaders), `mid` (regional leaders, roughly 200 to 2,000 staff), `small` (boutique or local).
- **Segment** (`industries.csv`): free text naming the firm's main line of work ("bridges", "water and wastewater", "heavy civil").
- **Location tiers** (`locations.json`): 1 = New York City, New Jersey, Boston, Washington DC, the Bay Area, Los Angeles; 2 = other large metros; 3 = smaller cities.

## Foundation

- **Branding lives in `phlux/branding.py`.** The repository and site links are derived from `GITHUB_REPOSITORY`, which GitHub Actions sets, so no file needs editing once the repository exists. Locally they show a `REPLACE_ME` placeholder.
- **A real run refuses to save when it cannot email.** If new internships are found while `config.json` still has the `REPLACE_ME` sender, the run stops before writing `storage.json`. Saving first would mark those postings as seen and the alert would be lost for good.
- **The weekly health report goes to the operator, not to Maysara.** It is sent to `EMAIL.health_to` if set, otherwise to the sender's own address. The original sent it to `EMAIL.to`.
- **`tracker/` was removed**, not moved. It was an Apps Script tied to another person's spreadsheet and nothing here uses it.
- **`GH_ACTIONS_TOKEN` is now optional.** The workflows fall back to the run's own token, which can push the bot's commits when the repository's workflow permissions are read/write.
- **Schedule.** `hourly.yml` keeps its file name (the loop refers to itself by it) but is now "Scrape Schedule": it ticks hourly and starts a scrape only between 7am and 10pm Eastern when the last one began at least 170 minutes ago. That gives about six runs a day (7, 10, 1, 4, 7, 10). The self-restarting loop was kept because the original's notes say GitHub's own cron fires only a few slots a day; the cost is a job that is always sleeping, which is free on a public repository only.
- **`--dry-run` on a seeding storage shows what is open.** A seeding run has nothing "new" by design, so the preview lists every open posting instead, with a banner saying so. `--send-test ADDRESS` emails that preview to the one address given and never to `EMAIL.to`.
- **The resume PDF and the build brief are git-ignored.** The repository is meant to be public and both hold personal details.
- **One pre-existing test failure was a Windows portability bug** (`%-d` in a date format in `phlux/health.py`); it is fixed rather than skipped.
