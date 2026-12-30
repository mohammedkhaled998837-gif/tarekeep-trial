# Contributing

## What a change has to pass

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q --cov=tarekeep --cov-report=term-missing
```

CI runs the same checks on Python 3.10, 3.11 and 3.12 across Linux, macOS and
Windows, audits the locked dependencies, and installs the built wheel to run
`tarekeep --version` and `db status` against a fresh database.

## Rules that keep the code honest

- **One home per piece of knowledge.** A vocabulary, a formula, a bucket edge or
  a rule lives in one module. Search before adding a helper.
- **Tests assert outcomes**, not shapes: exact cents, exact error codes, exact
  exit statuses. A test that only counts rows is not a test.
- **Behaviour is tested through the real entry point** where the behaviour is
  user-visible: call `entrypoint([...])` and check stdout, stderr and the
  returned status.
- **No code by script.** Files are written and reviewed one at a time.
- **Deletions are part of the change.** When a refactor replaces code, the old
  code goes in the same commit.
- **Modules stay small.** Split at real seams before a module passes roughly 300
  lines; nothing goes over 500.
- **No internal notes in the tree.** Working state belongs outside the
  repository; a test fails if a notes file, a log, a cache or a `.env` appears in
  the tracked tree.
- **Commits are one real change each**, described plainly, with a conventional
  prefix where it fits.

## Commit style

Mostly plain capitalized messages, with `feat:`, `fix:`, `refactor:`, `test:`,
`docs:` and `chore:` where they fit naturally. Each commit leaves the tree green.

## Reporting a defect

Include the command, the exit status, the error code and the smallest ledger that
reproduces it. Never attach a production ledger.

## Releasing

Tagging is the release: `git tag -a v0.6.0 -m "..." && git push --tags`.
The release workflow tests the tagged tree, refuses a tag that does not match
`tarekeep.__version__`, and attaches the wheel and sdist.

## Duplication

`python scripts/duplication.py` prints three numbers, and they are not
interchangeable. Command-body and sibling-function similarity measure designed
consistency: a command layer that handles every command the same way scores
higher there, and that is fine. Duplicated blocks and their share of statements
measure copied logic, and that must stay at zero; `tests/test_hygiene.py` fails
the build if a block of six statements appears in two modules.

The measurement reads statements, not lines: a signature split over six lines or
a call site that names its arguments is consistency, and counting it as
duplication is how a well-factored command layer reads as a copied one.

## Releasing

`python scripts/release.py X.Y.Z` is the only way a tag is made. It refuses a tree
with uncommitted changes, a package number that does not match the newest
changelog release, a number already tagged, and any red gate: the test suite with
the coverage floor, `ruff check .`, `ruff format --check .`, the command reference,
`ruff check --select S src`, and `mypy`. `--dry-run` runs every check and creates nothing. The tag message is built
from the changelog section plus the measured duplication numbers, so nobody types
a number into a tag by hand. A tag is never moved or remade; a bad release is
fixed by the next one, and the changelog records it.

### The two kinds of gate

A gate is announced in one place and one place only, and `tests/test_gate_consistency.py`
fails when the announcement and the workflows drift apart.

- **Local gate: blocks the tag.** Anything that runs on a plain checkout with no
  network and no docker - the tests and their coverage floor, `ruff check .`,
  `ruff format --check .`, the command reference, `ruff check --select S src`,
  `mypy`. These live in `GATES` in `scripts/release.py` and in both workflows, with
  the same numbers, so a red one stops the tag and the build together.
- **CI-only gate: blocks the build, not the tag.** Anything that needs the network
  or docker - `pip-audit` over the runtime set, the wheel build and install, the cross-platform
  matrix, publishing the release. These live in `CI_ONLY_GATES` in `scripts/release.py`
  and in the workflow alone, because the releasing machine cannot run them. They are
  never `continue-on-error`: a red one is a finding, and it is fixed.

`continue-on-error` is allowed only on a step named in `RECORDED_EXCEPTIONS` in
`scripts/release.py`, with the reason written down and repeated in the changelog of
the release that carries it. The duplication report is the one such step: the
numbers it prints are recorded, not enforced, and its zero-threshold check still runs.

## Fixing a defect

A test can hold a bug in place. When a wrong number was ever written into a test as
the expected value, the suite defends it: the fix then fails a test that was
supposed to be protecting the code. So the fix and the search for it belong in one
commit:

1. Fix the behaviour.
2. Search the tests for the value the bug produced - the old total, the old count,
   the old date - and correct every expectation that pinned it.
3. Write the old number, the new one and the reason into the CHANGELOG entry for the
   fix, so the change of a number in a test is a recorded correction and not a
   quiet edit.

A test that asserts the old, wrong value is worse than no test: it turns the defect
into a decision.

## Proving a fix

"Fails before, passes after" is a claim about two trees, and an editable install
makes it easy to test one tree twice. The package is installed in editable mode, so
a run inside an old worktree can still import the current source through the editable
finder, and the "before" run then proves nothing.

Prove it with one of these, and put the resolved path in the pull request:

1. A virtualenv inside the worktree with the package installed there, or
2. `git worktree add /tmp/old <commit-before-the-fix>`, copy the current test file
   into it, and run `PYTHONPATH=/tmp/old/src python -m pytest <test>` - then confirm
   `python -c "import tarekeep; print(tarekeep.__file__)"` prints the worktree path,
   not this one.

An unproven fix is reported as unproven. The failure message alone is not evidence:
the traceback has to come from the old tree.

## Security lint

`ruff check --select S src` runs in CI as a blocking step. The rules cannot tell a
query assembled from module constants and bound values from one assembled from
input, so `S608` is switched off for `src/tarekeep/domain/*` in
`pyproject.toml`, with the reason written beside the entry. Outside that folder a
built query is a finding: the one site in the command line carries its own
`# noqa: S608` with the reason on the line. Before adding either, a reviewer
checks three things: the concatenated text is a literal in this file, every value
reaches SQLite through the parameter mapping, and no identifier from a caller is
interpolated. Anything else is a finding to fix, not to suppress.
