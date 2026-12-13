"""Find civil engineering and construction companies phlux does not track yet, and the job board each one uses.

``python -m phlux.discovery`` runs the whole pipeline (weekly on GitHub Actions):

1. :mod:`~phlux.discovery.sources` gathers candidates from two hand-kept files:
   ``discovery/enr-seeds.csv`` (firms copied from published industry rankings,
   checked in rank order) and ``discovery/seeds.txt`` (``Name,website`` lines
   for companies heard about elsewhere).
2. :mod:`~phlux.discovery.tracked` skips those ``companies.csv`` already has,
   matching names, former names, domains and board slugs.
3. :mod:`~phlux.discovery.detect` finds each remaining company's board without a
   browser: it crawls a few pages of the company's site
   (:mod:`~phlux.discovery.crawl`), fingerprints the job systems they link
   (:mod:`~phlux.discovery.fingerprints`), and failing that guesses slugs on
   Greenhouse, Ashby and Lever, keeping a guess only when it is corroborated as
   the company's (:mod:`~phlux.discovery.identify`). Every board is then read
   with :func:`phlux.boards.board_postings`, as the bot would read it.
4. :mod:`~phlux.discovery.report` writes ``discovery/candidates.json`` and
   ``discovery/README.md`` with a ready-to-paste ``companies.csv`` row each.

Discovery only suggests: it never edits ``companies.csv``, ``lists/`` or storage.
"""
