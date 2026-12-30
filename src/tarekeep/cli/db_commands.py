"""Ledger file commands: status and migration."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.domain import observability
from tarekeep.domain.audit_check import verify as verify_ledger
from tarekeep.errors import RuleViolation
from tarekeep.store.migrations import applied_versions

COUNTED_TABLES = (
    "actors",
    "parties",
    "container_types",
    "deposit_rates",
    "party_rates",
    "containers",
    "movements",
    "deposit_holdings",
    "statements",
    "statement_disputes",
    "settlements",
    "count_sessions",
    "reservations",
    "audit_events",
)


@click.group()
def db() -> None:
    """Inspect and maintain the ledger file."""


@db.command("status")
@click.pass_obj
def status(context: AppContext) -> None:
    """Show where the ledger lives and what it holds."""
    connection = context.database.connection
    versions = applied_versions(connection)
    counts = {
        table: int(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608 - built from module constants, values bound
        for table in COUNTED_TABLES
    }
    payload = {
        "path": str(context.database.path),
        "schema_version": versions[-1] if versions else 0,
        "counts": counts,
    }
    lines = [
        f"ledger         {context.database.path}",
        f"schema version {payload['schema_version']}",
    ]
    lines.extend(f"{table:<14} {count}" for table, count in counts.items())
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@db.command("verify")
@click.option(
    "--check",
    "checks",
    multiple=True,
    help="Only these invariants, by name; repeat for more than one.",
)
@click.pass_obj
def verify(context: AppContext, checks: tuple[str, ...]) -> None:
    """Check the ledger's own invariants and report every finding."""
    report = verify_ledger(context.database.connection, only=list(checks) if checks else None)
    lines = [
        f"{'ok  ' if check.passed else 'FAIL'}  {check.name}: {check.description}"
        + (f" ({check.checked} checked)" if check.passed else "")
        for check in report.checks
    ]
    for check in report.checks:
        lines.extend(f"      {failure}" for failure in check.failures)
    lines.append("ledger is consistent" if report.ok else f"{report.failures} finding(s)")
    emit(
        Report(payload={"verification": report.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
    if not report.ok:
        raise RuleViolation(
            f"the ledger has {report.failures} inconsistency finding(s)",
            code="verify.inconsistent",
            findings=report.failures,
        )


@db.command("healthcheck")
@click.pass_obj
def healthcheck(context: AppContext) -> None:
    """Answer whether this installation is usable, for a supervisor to poll."""
    report = observability.health(context.database.connection, path=str(context.database.path))
    payload = {
        "ok": report.ok,
        "path": report.path,
        "schema_version": report.schema_version,
        "expected_schema_version": report.expected_schema_version,
        "findings": report.findings,
        "checks": [{"name": name, "passed": passed} for name, passed in report.checks],
    }
    lines = [
        f"{'ok  ' if report.ok else 'FAIL'}  {name}" for name, passed in report.checks if passed
    ]
    lines.extend(f"FAIL  {name}" for name, passed in report.checks if not passed)
    if report.schema_version != report.expected_schema_version:
        lines.append(
            f"FAIL  schema {report.schema_version} is not {report.expected_schema_version}; "
            "run `tarekeep db migrate`"
        )
    lines.append("healthy" if report.ok else "unhealthy")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
    if not report.ok:
        raise RuleViolation(
            "this installation is not usable",
            code="health.unhealthy",
            findings=report.findings,
        )


@db.command("migrate")
@click.pass_obj
def migrate(context: AppContext) -> None:
    """Apply any migrations this build carries."""
    applied = context.database.migrate()
    payload = {"applied": applied, "schema_version": applied[-1] if applied else 0}
    if applied:
        lines = tuple(f"applied migration {version}" for version in applied)
    else:
        lines = ("already up to date",)
    emit(Report(payload=payload, lines=lines), as_json=context.as_json, out=sys.stdout)
