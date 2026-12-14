<div align="center">

<a href="https://toyotacorrola.github.io/job_bot_civil/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/dustpan-dark.svg">
    <img src="assets/dustpan.svg" alt="Dustpan Civil" height="56">
  </picture>
</a>

<p>Internships, co-ops and student roles in civil, environmental, water, structural, geotechnical, transportation and construction engineering, read from employers' own job boards.</p>

<p>
  <a href="https://toyotacorrola.github.io/job_bot_civil/"><img src="https://img.shields.io/badge/browse-internships-1f5fff?style=flat-square" alt="Browse internships"></a>
  <a href="https://github.com/ToyotaCorrola/job_bot_civil/actions/workflows/job-scraper.yml"><img src="https://img.shields.io/github/actions/workflow/status/ToyotaCorrola/job_bot_civil/job-scraper.yml?branch=main&style=flat-square&label=scraper" alt="Scraper status"></a>
  <img src="https://img.shields.io/badge/roles_tracked-6k-475467?style=flat-square" alt="6,001 roles tracked">
</p>

<p><a href="https://toyotacorrola.github.io/job_bot_civil/"><b>Website</b></a> &nbsp;·&nbsp; <a href="listings/README.md"><b>All listings</b></a> &nbsp;·&nbsp; <a href="SETUP.md"><b>Setup</b></a></p>

</div>

## Latest roles

Showing the 0 most recent of 6,001 roles tracked across 445 companies. ⭐️ marks internships and co-ops. See [all listings](listings/README.md) for the full history.


<table>
  <thead>
    <tr>
      <th style="white-space: nowrap;">Company</th>
      <th style="width: 100%;">Role</th>
      <th style="width: 100px;">Date Found</th>
    </tr>
  </thead>
  <tbody>


  </tbody>
</table>

<sub>Updated every three hours, 7am to 10pm Eastern, by the <a href=".github/workflows/job-scraper.yml">job scraper</a>. Roles link straight to their postings where the job board gives one.</sub>

## About

A bot reads the careers boards of the companies in [`lists/civil.json`](lists/civil.json)
(how each is read is in [`companies.csv`](companies.csv)), records what it finds in
`storage.json`, and emails the new internships that pass three filters:

- **Field** ([`relevance.json`](relevance.json)): civil, environmental, water, structural,
  geotechnical, transportation and construction roles, plus data and analytics roles at those
  employers. Accounting, HR, marketing and the like are dropped.
- **Location** ([`locations.json`](locations.json)): New York, New Jersey, Boston, Washington DC,
  the Bay Area and Los Angeles first, then other large metros and smaller cities. Rural sites are dropped.
- **Class standing**: postings that ask for junior or senior standing are set apart; ones open to
  first- and second-year students are flagged.

Setting it up is in [`SETUP.md`](SETUP.md); the choices made building it are in [`DECISIONS.md`](DECISIONS.md).
