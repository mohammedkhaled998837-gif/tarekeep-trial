"""What a period's statements said, added up."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import from_to
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_value import statement_value
from tarekeep.money import format_cents


@reports.command("statement-value")
@click.option("--from", "from_text", required=True, help="First day statements were issued.")
@click.option("--to", "to_text", required=True, help="Last day statements were issued.")
@csv_option
@click.pass_obj
def statement_value_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """The money the period's statements carry, per customer and in total."""
    since, until = from_to(from_text, to_text)
    reading = statement_value(context.database.connection, since=since, until=until)
    rows = [
        (
            code,
            name,
            str(count),
            format_cents(closing),
            format_cents(forfeited),
        )
        for code, name, count, closing, forfeited in reading.rows
    ]
    totals = reading.totals
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "ISSUED", "CLOSING", "FORFEITED"),
        csv_headers=("party", "name", "issued", "closing", "forfeited"),
        closing=(
            f"opening   {format_cents(totals.opening_cents)}",
            f"charged   {format_cents(totals.charged_cents)}",
            f"refunded  {format_cents(totals.refunded_cents)}",
            f"forfeited {format_cents(totals.forfeited_cents)}",
            f"closing   {format_cents(totals.closing_cents)}",
        ),
        payload=reading.payload(),
    )
