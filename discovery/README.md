# Discovered companies

The civil engineering and construction companies in the seed files that dustpan-civil does not track yet,
and the job board each one uses. Written by `python -m dustpan.discovery` (weekly,
`.github/workflows/discovery.yml`); the full data is in [`candidates.json`](candidates.json).

**Last run 2026-12-13:** 0 candidates from enr, seeds · 0 already in `companies.csv` (skipped) · 0 with a job board dustpan can read · 0 with internships open now · 0 boards matched by name only · 0 unresolved.

**new** marks companies first seen in this run (0).

## Adding a company

1. Paste its row into `companies.csv`.
2. Add its name to the active list, `lists/civil.json`. The bot only scrapes companies in that list,
   so a row in `companies.csv` alone is never read.
3. Check `seed_new_companies` in `storage.json`: while it is false, the first scrape treats every
   current posting as new (only internships are emailed).

To check a company by hand: `python -m dustpan.discovery detect <careers-or-company-url>`.
To have one checked every run, add a `Name,website` line to [`seeds.txt`](seeds.txt), or a row to
[`enr-seeds.csv`](enr-seeds.csv) (`name,website,enr_list,rank,hq,offices`) when it comes from a
published ranking.
Boards with more than 50 postings get `->FILTER:intern` so storage keeps only internships.

## With internships open (0)

None.

## With a job board, no internships right now (0)

None.

## Matched by name only — check before adding (0)

None.

## Unresolved (0)

None.

## Already tracked (0)

Skipped because they match a `companies.csv` row.
