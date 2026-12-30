"""How much of the pool the customers' money covers."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit
from tarekeep.cli.report_commands import reports
from tarekeep.domain.pool_coverage import pool_coverage
from tarekeep.money import format_cents


@reports.command("coverage")
@click.option("--as-of", "as_of_text", default=None, help="The day to read; today by default.")
@click.pass_obj
def coverage_report(context: AppContext, as_of_text: str | None) -> None:
    """The pool's value against the deposit money held against it."""
    on = day_or_today(context, as_of_text, field="as-of")
    reading = pool_coverage(context.database.connection, on=on)
    lines = [
        f"pool       {format_cents(reading.pool_value_cents)} at today's deposits",
        f"owed       {format_cents(reading.deposit_owed_cents)} of deposit on the lots out",
        f"held       {format_cents(reading.cash_held_cents)} of deposit money in hand",
        f"uncovered  {format_cents(reading.uncovered_cents)} of the pool is the operator's own",
        f"covered    {reading.share * 100:.0f}% by customer money on {on.isoformat()}",
    ]
    emit(
        Report(payload={"coverage": reading.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
