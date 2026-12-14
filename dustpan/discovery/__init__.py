"""Find civil engineering and construction companies dustpan does not track yet, and the job board each one uses.

``python -m dustpan.discovery`` runs the whole pipeline (weekly on GitHub Actions):

1. :mod:`~dustpan.discovery.sources` gathers candidates from two hand-kept files:
   ``discovery/enr-seeds.csv`` (firms copied from published industry rankings,
   checked in rank order) and ``discovery/seeds.txt`` (``Name,website`` lines
   for companies heard about elsewhere).
2. :mod:`~dustpan.discovery.tracked` skips those ``companies.csv`` already has,
   matching names, former names, domains and board slugs.
3. :mod:`~dustpan.discovery.detect` finds each remaining company's board without a
   browser: it crawls a few pages of the company's site
   (:mod:`~dustpan.discovery.crawl`), fingerprints the job systems they link
   (:mod:`~dustpan.discovery.fingerprints`), and failing that guesses slugs on
   Greenhouse, Ashby and Lever, keeping a guess only when it is corroborated as
   the company's (:mod:`~dustpan.discovery.identify`). Every board is then read
   with :func:`dustpan.boards.board_postings`, as the bot would read it.
4. :mod:`~dustpan.discovery.report` writes ``discovery/candidates.json`` and
   ``discovery/README.md`` with a ready-to-paste ``companies.csv`` row each.

Discovery only suggests: it never edits ``companies.csv``, ``lists/`` or storage.
"""
