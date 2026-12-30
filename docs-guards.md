# Guard files

The files a reader trusts before they trust the code, and the test that fails if
one of them loses what it promises. A file listed here is checked for its anchors:
the headings, commands and statements that make it useful. Removing one is a
change to what the project says about itself, so it has to be a deliberate change
to this table as well.

`tests/test_guards.py` reads this table. A file that disappears, or an anchor that
disappears from it, fails the build with the file and the anchor named.

| file | test | anchors |
| --- | --- | --- |
| README.md | test_every_guard_file_keeps_its_anchors | ## Install; ## Commands; ## First run; docs-commands.md; docs-runbook.md; CHANGELOG.md |
| docs-runbook.md | test_every_guard_file_keeps_its_anchors | db verify; periods review; periods changes; reports reconciliation |
| docs-commands.md | test_every_guard_file_keeps_its_anchors | # Command reference; tarekeep reports reconciliation; tarekeep db verify |
| CHANGELOG.md | test_every_guard_file_keeps_its_anchors | ## Unreleased; Duplication at this release; ## 0.18.0 |
| CONTRIBUTING.md | test_every_guard_file_keeps_its_anchors | ## Security lint; ## Fixing a defect; ## Proving a fix; scripts/release.py; ruff check --select S src |
| SECURITY.md | test_every_guard_file_keeps_its_anchors | What the audit trail is; attribution, not authentication; security boundary |
| ARCHITECTURE.md | test_every_guard_file_keeps_its_anchors | ## Layers; ## Schema; ## Reconciliation |
| docs-data.md | test_every_guard_file_keeps_its_anchors | # Data, logging and egress; ## What the ledger stores |
