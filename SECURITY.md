# Security

## What the audit trail is

Every mutation writes an `audit_events` row in the same transaction as the
change it describes: who signed it, when, what the record looked like before and
after. The change and its signature commit or roll back together, so there is no
window where one exists without the other.

## What it is not

The actor on an event is **attribution, not authentication**. `--actor` names
who is signing; the tool does not verify that the person running the command is
that person. Anyone with write access to the ledger file can run a command as
any active actor, and anyone with file access can edit the database directly.

Read this as: the trail tells you what the tool was told, and it makes silent
change hard in normal operation. It does not defend against an operator with
filesystem access. Treat the ledger file as the security boundary.

## Files and permissions

- The database file is created `0600`. SQLite's write-ahead log and shared
  memory files inherit the process umask.
- Backups are created `0600` as well.
- No credentials are stored in the ledger, and no secret is read from anywhere
  except the process environment.

## Input handling

- Every value reaches SQL as a bound parameter. An `IN` list travels as one JSON
  parameter read back through `json_each`.
- Table and column names never come from input: they are looked up in a closed
  allowlist, and anything else is refused with `store.identifier_refused`.
- Money is parsed through `Decimal` against a strict pattern. Fractions of a
  cent, thousands separators, exponents and stray characters are refused, not
  coerced.
- Identifiers are validated against a pattern before use, and every reference is
  resolved to a stored record before anything is written.

## Refusals over repairs

The tool refuses rather than corrects. A return of more containers than a party
holds, a rate dated before the latest one, a second statement over the same
days, a container that is not available: each is a typed error with a stable
code and a non-zero exit status. Nothing is clamped, defaulted or skipped
silently.

## Roles

| Role | May |
| --- | --- |
| `operator` | Read, record movements, import |
| `supervisor` | Everything an operator may, plus master data, deposit rates, counts, statements, write-offs, database maintenance |
| `auditor` | Read and issue statements |

Roles are checked before a write, and a deactivated actor may do nothing.

## Dependency audit

The build audits the **runtime set** - the packages `pip install tarekeep` brings,
resolved from `uv.lock` with the development group left out - with `pip-audit`, run
by `scripts/audit_runtime.py`, in the `pip-audit over the runtime dependencies` CI
step. It does not audit the toolchain: pytest, ruff, mypy,
pytest-cov and their transitive dependencies are build-time code that never reaches a
user, and a red audit for one of them is not a finding about this project. The step
is blocking; it is never `continue-on-error`. A red result on a shipped package is
fixed by upgrading it, and only a documented skip with its reason on the line is
accepted.

Known development-only exceptions, recorded here by name:

| Package | Advisory | Why it is not shipped |
| --- | --- | --- |
| `filelock` | CVE-2026-144388 | Reached only through the development toolchain; no fixed release supports Python 3.10, and it is not installed with the package. |

## Updating dependencies

- **Weekly, the maintainer** runs `uv lock --upgrade`, then `uv sync --locked` and the
  full gate list (`ruff check .`, `ruff format --check .`, `mypy`, `pytest`). A
  runtime upgrade that changes behaviour gets its own `fix:` commit with the test that
  covers it.
- **Every push and pull request, the build** runs `pip-audit` over the runtime set in
  the `pip-audit over the runtime dependencies` step. A red result is fixed by
  upgrading the package; the step is never allowed to fail.
- **The release** re-runs the local gates through `scripts/release.py`, which includes
  `ruff check --select S src`. The audit is CI-only because it needs the package index,
  and `CONTRIBUTING.md` says so.

## Reporting a problem

Open an issue with the command, the exit status and the error code. Do not
include a copy of a production ledger.
