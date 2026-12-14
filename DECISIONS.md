# Decisions

Short notes on choices made while turning the robotics scraper into dustpan-civil, so they can be revisited.

## Vocabulary

- **Sectors** (`industries.csv`): `civil_design`, `structural`, `water_env`, `geotech_materials`, `transportation`, `construction`, `cm_program_mgmt`, `public_agency`, `federal`, `utility`, `developer_owner`, `aec_software`, `manufacturer`.
- **Tiers** (`industries.csv`): `top` (national or global leaders), `mid` (regional leaders, roughly 200 to 2,000 staff), `small` (boutique or local).
- **Segment** (`industries.csv`): free text naming the firm's main line of work ("bridges", "water and wastewater", "heavy civil").
- **Location tiers** (`locations.json`): 1 = New York City, New Jersey, Boston, Washington DC, the Bay Area, Los Angeles; 2 = other large metros; 3 = smaller cities.

## Foundation

- **Branding lives in `dustpan/branding.py`.** The repository and site links are derived from `GITHUB_REPOSITORY`, which GitHub Actions sets, so no file needs editing once the repository exists. Locally they show a `REPLACE_ME` placeholder.
- **A real run refuses to save when it cannot email.** If new internships are found while `config.json` still has the `REPLACE_ME` sender, the run stops before writing `storage.json`. Saving first would mark those postings as seen and the alert would be lost for good.
- **The weekly health report goes to the operator, not to Maysara.** It is sent to `EMAIL.health_to` if set, otherwise to the sender's own address. The original sent it to `EMAIL.to`.
- **`tracker/` was removed**, not moved. It was an Apps Script tied to another person's spreadsheet and nothing here uses it.
- **`GH_ACTIONS_TOKEN` is now optional.** The workflows fall back to the run's own token, which can push the bot's commits when the repository's workflow permissions are read/write.
- **Schedule.** `hourly.yml` keeps its file name (the loop refers to itself by it) but is now "Scrape Schedule": it ticks hourly and starts a scrape only between 7am and 10pm Eastern when the last one began at least 170 minutes ago. That gives about six runs a day (7, 10, 1, 4, 7, 10). The self-restarting loop was kept because the original's notes say GitHub's own cron fires only a few slots a day; the cost is a job that is always sleeping, which is free on a public repository only.
- **`--dry-run` on a seeding storage shows what is open.** A seeding run has nothing "new" by design, so the preview lists every open posting instead, with a banner saying so. `--send-test ADDRESS` emails that preview to the one address given and never to `EMAIL.to`.
- **The resume PDF and the build brief are git-ignored.** The repository is meant to be public and both hold personal details.
- **One pre-existing test failure was a Windows portability bug** (`%-d` in a date format in `dustpan/health.py`); it is fixed rather than skipped.

## Company list

- **Every row in `companies.csv` was run and read postings before it was added.** `discovery/civil-companies-report.md` records what each read that day; December is before most summer postings open, so many good rows show no internships yet.
- **Agencies and utilities carry a size tier like everyone else** (`top`, `mid`, `small`); "public" and "utility" are sectors (`public_agency`, `utility`), so a filter on either works without a second meaning for the tier column.
- **A board with over about fifty postings gets a `FILTER`** of student words (intern, co-op, student, trainee, aide, apprentice, fellow, summer, pathways, cadet, undergraduate); very large boards also search by keyword in the Link. Small boards are read whole.
- **Firms that share a board share a row**, named for the group with its members in brackets (Trilon Group; Exelon's utilities; NYC City Jobs for DEP, DDC, DOT and the rest).
- **Acquired firms are not listed separately.** Their postings are on the buyer's board, and the report's dropped table says which.
- **A NEOGOV agency was added only when its page title names the agency.** Guessed addresses that opened a page with a generic title were left out.
- **USAJOBS agencies are not in the list yet** (see Adapters).
- **Careers mailbox addresses were removed from the reports**, so the recipient's is the only address in the repo.
- **One small contractor is left out because its name matches the old-owner check in the brief.** The only other matches to that check are three real town names in the Census place file.
- **`discovery/seeds.txt` holds the companies whose board could not be read**, so each discovery run tries them again.

## Filters

- **Relevance order.** A title is checked against, in order: role phrases that always count ("project controls", "field engineer", "civil engineering"); excluded functions (accounting, HR, marketing, legal, IT, trades); discipline words; disciplines nobody asked for (electrical, mechanical, architecture, nursing); adjacent work (data, Python, planning); a bare "engineering"; vague office words (operations, administrative, technology). Excluded functions beat discipline words, so "Business Operations Intern - Construction Operations" and "Marketing Intern - Water Group" stay out, while "Finance & Project Controls Intern" stays in because a role phrase is checked first. Every list is in `relevance.json`.
- **A description can only add, never remove.** It rescues a title that names no discipline, or a vague one like "Operations Intern", when it asks for a degree in an in-scope field. It never rescues an excluded function. Only a field named within about 170 characters after a degree word counts, so a firm's "we are a leading civil engineering company" boilerplate is not a signal.
- **"Engineering Intern" with no discipline is `strong`** at engineering employers (labelled "engineering"), because at a utility or DOT that is usually the civil or general program. At a software firm it is excluded.
- **Architecture, MEP and electrical/mechanical internships are excluded.** They are real AEC roles but not what was asked for. Move the words out of `other_disciplines` in `relevance.json` to include them.
- **Trade apprenticeships are excluded** (electrician, lineworker, carpenter, union apprentice). "Apprentice" is kept as an internship word because some agencies use it for engineering students.
- **Descriptions are read at scrape time and not stored.** Only what alerts need is kept with the posting: `standing`, `standing_line` and `fields` (the in-scope degree fields asked for). Only boards that send descriptions with their list (Greenhouse, Lever, Ashby, Pinpoint, Teamtailor, USAJOBS) give these; for Workday, iCIMS, Oracle and ADP boards the title alone decides, so most of their postings carry no class-standing badge. Fetching each posting's page would fix that at the cost of one request per new internship; it was left out to keep runs light.
- **Class standing.** Maysara graduates in May 2029 (`GRADUATION_YEAR` in `dustpan/standing.py`). A graduation window that ends before 2029 ("graduating in 2027 or 2028") counts as upperclass-only; one that reaches 2029 counts as open to her. "Must have completed your sophomore year" is upperclass-only, since she will have finished only her first year by Summer 2027. When a posting names both ("sophomores, juniors and seniors"), it is open to underclassmen.
- **Past seasons.** A season counts as past once it has begun: Spring on March 1, Summer on July 1, Fall on October 1 of its year. A title with no year is never past; one naming several seasons is past only when all of them are. A year with no season is past once that year is over.
- **Location matching uses distance, not only lists.** A metro accepts a town on its list, a town within a set number of miles of one of its centres (measured on the Census place data the site map already ships), or any town in a listed state (New Jersey, Rhode Island, DC). That keeps suburbs in without listing every one, and still drops rural places: Watertown NY and Ithaca NY are out of scope.
- **Tier 1 is generous**, as asked: all of New Jersey; Long Island, Westchester and Fairfield County with New York; Hartford and New Haven; Worcester and Lowell with Boston; Baltimore, Columbia and Annapolis with Washington; Sacramento with the Bay Area; Orange County, the Inland Empire and San Diego with Los Angeles.
- **A location that cannot be placed is kept and labelled.** "Multiple Locations", a bare state, or "Omaha, NE +3" (the board names one place and counts the rest) is `unknown`, which `LOCATION_POLICY.allow_unknown` keeps by default. Only a posting whose every named place is out of scope is dropped.
- **A bare "New York" means the city.** Boards that write only "New York" nearly always mean it.
- **`has_internships` now means "has something to email".** A run that finds only accounting interns or rural postings sends nothing; the postings are still stored.

- **A title is judged part by part, the job before the team.** "Electrical Engineering Intern - Aviation & Federal" was being kept as transportation because of the team's market; the first part of a title that names a role, an excluded function or a discipline now decides. Found in the first full scrape, along with law, leasing and security interns and roles open only to returning interns, which are now excluded.
- **Some roles are closed to a new applicant whatever else the title says** (`restricted` in `relevance.json`): "For Current/Former Interns Only", "Returning Intern", "New Grad", DoD SkillBridge, union apprenticeships, "Students ONLY" of one named university.
- **What a student job is called does not decide.** "Internship Program", "Student Assistant", "General Applicant Pool", "College Aide" are `neutral_phrases`: they are set aside before the vague-function words (program, assistant, services) are checked, so Walsh's "Internship Program - Bay Area" is kept as an internship with no discipline stated.
- **Agencies and utilities keep a no-discipline title only when it is bare.** They hire across every function, and the excluded list can never name them all ("Revenue Intern", "Labor Relations", "Continuous Improvement"). At employers in `bare_title_sectors` a title is `generic` only when nothing is left once the student-job words are taken out ("College Aide", "Summer Intern", "Student Intern, Level II"). Engineering and construction firms still keep unknown functions as `generic`, because there an unnamed team is usually an engineering one. The cost: an agency internship in the field whose title uses none of the listed words is missed; add the word to `disciplines`.
- **Power, controls, piping, process and missile work are other disciplines**, with electrical and mechanical. EH&S, hydrogeology, geophysics, laboratory, building science and ecosystem restoration are named in-scope ones.
- **Adjacent work is badged by what it is**: planning, energy, or data & analytics (`adjacent_badges`).
- **Connecticut counts statewide as tier 1.** Its towns are close together and the Census place file leaves many out; a state with no rural interior worth excluding is simpler listed whole, as New Jersey is.
- **Towns the Census place file does not list are named in `locations.json`.** New England towns, Pennsylvania and Michigan townships and New York neighbourhoods are not Census "places", so distance cannot be measured for them; the suburbs that turned up in real postings (Acton MA, Worcester PA, Canton MI, East Elmhurst NY) and their neighbours are listed under their metro.
- **A location that names a state but no real town is undecided, not rural.** "Nationwide, CA", "Field Assignment, KS", "Florida, FL", a county, or a town written without its state that several states share is `unknown` and kept with the "location not stated" label. A named town that no metro accepts is still dropped.
- **More board styles are read**: "US | NY | New York - address", "US.FL.Orlando.address", "Houston, US-TX, United States", "Westwood-MA", "Minneapolis/St Paul, MN", towns and states run together without commas, a borough or neighbourhood alone, "Greater X Area" and "X Metro".
- **A place abroad followed by "+3" is out of scope.** "Birmingham, United Kingdom +3" names a foreign place; the uncounted others are not assumed to be in the US. A US town off the map followed by "+2" stays undecided.

## Adapters

- **USAJOBS rows are prepared but not installed.** The API needs a key, and calling it without one is not permitted, so the twelve agency rows sit in `discovery/usajobs-rows.csv` with a command that runs them once the key exists (`SETUP.md` step 3). The agency codes were written from memory and are the first thing that command checks. The test fixtures follow the documented response shape; they were not recorded from a live call.
- **USAJOBS rows search by hiring path, not by series.** Pathways interns are advertised under the student-trainee series (0899 and its siblings), not 0810 or 0819, so `hp=student` per agency reads every student job and the relevance filter picks the engineering ones. A row can still add `j=0810` and the like.
- **A row whose adapter lacks its key is left out of the run**, rather than returning nothing. Returning nothing would let the closure tracker mark every stored federal posting closed.
- **USAJOBS rows do not narrow by location in the API** by default; `locations.json` stays the one place that decides. `@usajobs:metros` sends the tier 1 and 2 metro centres with a radius for anyone who wants the API to narrow instead.

- **Five more adapters, chosen by how many wanted employers each one unblocked:** NEOGOV (about twenty city, county and transit agencies), UKG Pro (Brown and Caldwell, Halff, Ardurra, LJA, DASNY and others), UKG Ready (NJ Turnpike, GPI, Barton & Loguidice), ApplicantPro (MWRA, Psomas, S&ME) and Taleo Enterprise (HDR, Commonwealth of Massachusetts). All five read the same JSON or HTML fragment the board's own page loads, with no login and no key.
- **Left unreadable on purpose:** Dayforce, Cornerstone, ClearCompany, CalCareers, PeopleSoft and SilkRoad each block fewer than five wanted employers or need a browser session. They are listed with their URLs in `discovery/civil-unreadable.md`.
- **Taleo Enterprise rows search by keyword** (`keyword=intern` in the Link). HDR lists over two thousand postings; reading them all on every run to keep two hundred is wasteful and slow.
- **NEOGOV reads in title order.** The newest-first order changes between pages, so postings were read twice and others missed.
- **NEOGOV rows carry a home (`@neogov:Los Angeles, CA`).** Agencies often give a street address or a building as the location; the home places those postings on the map.
- **An iCIMS portal that only forwards to another site is an error.** Several firms kept the portal address but moved their listings to a branded site; the old behaviour read that as "no jobs" and would have marked stored postings closed.
- **Bot challenges are not worked around.** Boards that answer scripts with a CAPTCHA or a JavaScript challenge (Systra, NJ Transit, New Jersey civil service) are listed as unreadable.
- **SuccessFactors sites that draw their job list with a script are read through the site's own search service.** The older template puts the jobs in the page; the newer one asks `/services/recruiting/v1/jobs`, ten at a time. The row's Link carries the keyword (`q=intern`), since such sites list thousands of jobs.
- **Taleo Business Edition is read in one session**, because its "next page" links only work with the cookie the first page set. Before this a long board stopped at its first page.
- **UKG Ready is read on all three of its hosts** (saashr.com, mykronos.com, entertimeonline.com) and with a company id that is a name as well as a number. ApplicantPro is also read on applicantpool.com.
- **A shortfall warning needs a real gap.** Taleo Enterprise and SuccessFactors report totals that count a posting once per location; a warning is written only when more than three postings and more than a tenth of the total are missing.

## Tagging, website and discovery

- **`industries.csv` is `Name,Sector,Tier,Segment`**; an untagged company is sector "unknown" with no tier.
- **Title domains, in match order:** bim_cad, survey_gis, data_analytics, materials, structural, geotechnical, water_env, transportation, construction. Bridges count as structural. A plain "Civil Engineering Intern" is "other".
- **"Staff" is not a senior title.** Staff Engineer is the entry-level title at most civil firms.
- **The website's internship view applies the email's relevance, out-of-scope and past-season tests**, but not `LOCATION_POLICY` tiers or `hide_upperclass_only`: the site has its own filters for those. Internships the email drops stay visible, unstarred, under All jobs.
- **Discovery is seed-driven.** It checks `discovery/enr-seeds.csv` by rank, then `discovery/seeds.txt`. The accelerator and startup-directory sources are gone, and with them the batch check that confirmed a guessed board.
- **`discovery/enr-seeds.csv` names firms and the ranking each is expected on, with no ranks.** ENR's lists are paywalled and ranks written from memory would be invented; add them from enr.com and discovery checks the best-ranked firms first.
- **Site and dashboard templates take the project name, tagline and links from placeholders** filled at build time, so a rename is one edit.
- **The website's scripts were exercised with a stub page, not a real browser.**
