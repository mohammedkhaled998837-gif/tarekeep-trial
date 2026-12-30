"""Health and metrics for an unattended deployment.

A depot runs the tool from cron and from a container, where nobody is watching a
terminal. Two things a supervisor needs are therefore part of the tool rather
than something the operator writes in shell: one command that answers "is this
installation usable right now", and one that writes the pool's numbers in the
text format a metrics collector already reads.

Neither command changes the ledger. Health reads it, metrics reads it and writes
a file next to it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.domain.audit_check import verify as verify_ledger
from tarekeep.domain.containers import state_counts
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.spec.enums import ContainerState
from tarekeep.store.migrations import MIGRATIONS, applied_versions


@dataclass(frozen=True)
class Health:
    """Whether the installation can be used, and why not when it cannot."""

    path: str
    schema_version: int
    expected_schema_version: int
    findings: int
    checks: tuple[tuple[str, bool], ...]

    @property
    def ok(self) -> bool:
        """A usable ledger is at the current schema and consistent with itself."""
        return (
            self.schema_version == self.expected_schema_version
            and self.findings == 0
            and all(passed for _, passed in self.checks)
        )


def health(connection: sqlite3.Connection, *, path: str) -> Health:
    """Read the ledger and decide whether this installation is usable."""
    versions = applied_versions(connection)
    schema_version = versions[-1] if versions else 0
    expected = MIGRATIONS[-1].version
    report = verify_ledger(connection)
    checks = tuple((check.name, check.passed) for check in report.checks)
    return Health(
        path=path,
        schema_version=schema_version,
        expected_schema_version=expected,
        findings=report.failures,
        checks=checks,
    )


def metrics(connection: sqlite3.Connection, *, movements_since: date) -> str:
    """The pool's numbers as Prometheus text exposition.

    One gauge per reading, labelled where a label is what makes the reading
    useful: a collector that sees ``tarekeep_containers{state="issued"}`` can
    alert on one state instead of parsing a single total.
    """
    lines: list[str] = []
    counts = state_counts(connection)
    lines.append("# HELP tarekeep_containers Containers in each lifecycle state.")
    lines.append("# TYPE tarekeep_containers gauge")
    for state in ContainerState:
        lines.append(f'tarekeep_containers{{state="{state.value}"}} {counts.get(state.value, 0)}')

    lines.append("# HELP tarekeep_deposit_value_cents Deposit value outstanding.")
    lines.append("# TYPE tarekeep_deposit_value_cents gauge")
    lines.append(f"tarekeep_deposit_value_cents {exposure_cents(connection)}")

    lines.append("# HELP tarekeep_movements_recorded Movements in the ledger.")
    lines.append("# TYPE tarekeep_movements_recorded counter")
    total = int(connection.execute("SELECT count(*) FROM movements").fetchone()[0])
    recent = int(
        connection.execute(
            "SELECT count(*) FROM movements WHERE occurred_on >= :since",
            {"since": movements_since.isoformat()},
        ).fetchone()[0]
    )
    lines.append(f'tarekeep_movements_recorded{{window="all"}} {total}')
    lines.append(f'tarekeep_movements_recorded{{window="since"}} {recent}')

    lines.append("# HELP tarekeep_schema_version Applied schema version.")
    lines.append("# TYPE tarekeep_schema_version gauge")
    versions = applied_versions(connection)
    lines.append(f"tarekeep_schema_version {versions[-1] if versions else 0}")

    lines.append("# HELP tarekeep_last_movement_timestamp_seconds Last movement, as a Unix time.")
    lines.append("# TYPE tarekeep_last_movement_timestamp_seconds gauge")
    last = connection.execute("SELECT max(recorded_at) AS last FROM movements").fetchone()["last"]
    lines.append(f"tarekeep_last_movement_timestamp_seconds {_unix_seconds(last)}")
    return "\n".join(lines) + "\n"


def _unix_seconds(stamp: object) -> int:
    """A stored timestamp as whole Unix seconds, or ``0`` when nothing is recorded."""
    if not stamp:
        return 0

    return int(datetime.fromisoformat(str(stamp)).timestamp())
