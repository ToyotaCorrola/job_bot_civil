# Setting up dustpan-civil

Everything is prepared locally. Nothing has been pushed, no GitHub repository exists yet, and no email has been sent. These are the steps only you can do, in order.

## 1. Configure email addresses as secrets

Alerts are sent through Gmail from an account you control (a spare Gmail account is best: the bot also trashes its own old alerts in that mailbox). Add these as repository Actions secrets; do not put email addresses in `config.json`:

| Secret | What it is |
| --- | --- |
| `EMAIL_FROM` | Sender address shown on alerts |
| `EMAIL_TO` | Alert recipient |
| `EMAIL_LOGIN` | Gmail account used to authenticate (often the same as `EMAIL_FROM`) |

For local runs, set the same names as environment variables in your shell. To test on yourself first (step 7), temporarily set `EMAIL_TO` to your own address.

Optional: add `"health_to": "you@example.com"` to get the Monday scraper-health report somewhere other than the sender's own inbox. It never goes to `to`.

## 2. Get a Gmail app password

1. Sign in to the sender account and turn on 2-Step Verification: <https://myaccount.google.com/security>.
2. Open <https://myaccount.google.com/apppasswords>, create an app password named `dustpan-civil`, and copy the 16 characters.

The bot reads it from the `GMAIL_APP_PASSWORD` environment variable. It is never written to a file.

## 3. Request a USAJOBS API key (optional, for federal internships)

1. Go to <https://developer.usajobs.gov/apirequest/> and request a key with your email address.
2. The key arrives by email. You need two values: the key itself and the email address you requested it with.

Without them any `@usajobs` row is skipped with one log line, and everything else runs normally.

The federal rows are **not in `companies.csv` yet**, because they could not be run without a key. They are ready in `discovery/usajobs-rows.csv` (Army Corps, EPA, USGS, National Park Service, NAVFAC, FHWA, FEMA, NRCS, Reclamation, GSA, NOAA, Energy). Once you have the key:

```bash
export USAJOBS_API_KEY=...            # PowerShell: $env:USAJOBS_API_KEY = "..."
export USAJOBS_USER_AGENT_EMAIL=...   # the address the key was issued to
python -m dustpan.adapters.usajobs discovery/usajobs-rows.csv
```

That runs every row and prints what it read. A row marked `EMPTY` most likely has a wrong agency code (they were written from memory): look the agency up at <https://data.usajobs.gov/api/codelist/agencysubelements> and fix the `a=` value. Then, for each row that reads postings, copy `Name,Link,ClassName` into `companies.csv`, `Name,Sector,Tier,Segment` into `industries.csv`, and the name into `lists/civil.json`, as in step 9.

## 4. Create the GitHub repository and push

Create the repository as **private** if you want the project visible only to you and its collaborators. GitHub Actions usage for private repositories counts against your account's included minutes and storage.

```bash
# In this directory. Create an empty repo named dustpan-civil on github.com first (no README, no licence).
git branch -M main
git remote add origin https://github.com/<your-username>/dustpan-civil.git
git push -u origin main
```

Then edit `.github/CODEOWNERS` and replace `@REPLACE_ME` with your GitHub username.

The README, the site and the email footer work out the repository's address by themselves when they run on GitHub; nothing else needs editing.

## 5. Add the secrets

Repository → Settings → Secrets and variables → Actions → New repository secret.

| Secret | Needed | What it is |
| --- | --- | --- |
| `EMAIL_FROM` | yes | sender address shown on alerts |
| `EMAIL_TO` | yes | alert recipient |
| `EMAIL_LOGIN` | yes | Gmail account used to authenticate |
| `GMAIL_APP_PASSWORD` | yes | the app password from step 2 |
| `USAJOBS_API_KEY` | optional | the key from step 3 |
| `USAJOBS_USER_AGENT_EMAIL` | optional | the email address the USAJOBS key was requested with |
| `GH_ACTIONS_TOKEN` | optional | a personal access token with `repo` scope; without it the run's own token pushes the bot's commits |
| `ICONS_ID` | optional | a Brandfetch client id, for company logos; without it there are simply no logos |

Also check Settings → Actions → General → Workflow permissions is set to **Read and write permissions**, so the bot can commit `storage.json`.

## 6. Turn on GitHub Pages

Settings → Pages → Build and deployment → Source: **GitHub Actions**. The scraper workflow publishes the site after each run. Until this is switched on, the "pages" job fails harmlessly and the scrape itself still succeeds.

## 7. Send one test email to yourself

Do this before the real first run, with `EMAIL_TO` set to **your own** address.

```bash
python -m venv venv
venv/Scripts/pip install -r requirements.txt        # macOS/Linux: venv/bin/pip
$env:EMAIL_FROM = "your-sender@example.com"          # Set EMAIL_TO and EMAIL_LOGIN too
$env:EMAIL_TO = "you@example.com"
$env:EMAIL_LOGIN = "your-sender@example.com"
$env:GMAIL_APP_PASSWORD = "xxxxxxxxxxxxxxxx"       # macOS/Linux: export each variable instead

python main.py --dry-run                            # scrapes, writes out/preview.html, sends nothing
python main.py --dry-run --send-test you@gmail.com  # the same preview, emailed to that one address only
```

`--dry-run` never writes `storage.json` and never emails `EMAIL.to`. Open `out/preview.html` in a browser to see exactly what the email looks like, and `out/scrape-report.md` for what each company returned.

When the test email looks right, restore the intended `EMAIL_TO` secret value in the repository settings.

## 8. The first real run seeds silently

`storage.json` ships as `{"seed_new_companies": true, "companies": {}}`. While that flag is on, a company with nothing stored yet has everything on its board recorded as backlog (dated `N/A`) and **not** emailed. So the first run sends nothing: it only learns what is already open. From the second run on, only postings that appear after that are emailed.

Leave the flag on. It also covers companies you add later: their existing postings are recorded quietly and only new ones alert.

To start the first run: Actions → **Job Scraper** → Run workflow. Then start the schedule once: Actions → **Scrape Schedule** → Run workflow. After that it keeps itself going, scraping about every 3 hours between 7am and 10pm Eastern.

If Maysara should also see what is open right now (the backlog the first run records silently), send her `out/preview.html` from a dry run, or point her at the site.

## 9. Adding a company later

```bash
python -m dustpan.discovery detect https://www.example-engineers.com
```

This prints the board it found and a ready-made row. Then:

1. Paste the `Row:` line into `companies.csv`.
2. Add a line to `industries.csv`: `Name,Sector,Tier,Segment` (sectors and tiers are listed at the top of `DECISIONS.md`).
3. Add the name to `"companies"` in `lists/civil.json`.
4. Check it: `python main.py --dry-run` and look for the company in `out/scrape-report.md`.

If `detect` finds nothing, the company may use a job system the tool does not recognise from the page. `discovery/civil-unreadable.md` lists the ones already tried, with the reason.

## 10. Tuning what gets emailed

No code changes are needed for any of these:

- `relevance.json`: the discipline keywords, the adjacent keywords and the exclusions.
- `locations.json`: the metros and towns in each tier.
- `config.json` → `LOCATION_POLICY`: which tiers to accept, and whether remote and unstated locations are kept.
- `config.json` → `hide_upperclass_only`: set to `true` to drop postings that need junior or senior standing instead of listing them in the lower section.

How a posting is judged, in order: it must be an internship, co-op or student role; not for a season already under way or over ("Summer 2026" in December 2026); in the field (`relevance.json`); and somewhere `locations.json` covers. Every `--dry-run` writes two files for checking this: `out/scrape-report.md` shows for each company how many postings each step removed, and `out/scrape-decisions.csv` lists every internship read with what was decided about it and why.

Check an edge case from the command line:

```bash
python -m dustpan.location_filter "Hauppauge, NY"
python -m dustpan.relevance "Project Controls Intern" --sector construction
```
