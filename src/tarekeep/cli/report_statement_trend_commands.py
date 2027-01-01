"""What the statements issued each month came to."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_trend import statement_trend
from tarekeep.money import format_cents


@reports.command("statement-trend")
@period_options("First period end to read.", "Last period end; today by default.")
@csv_option
@click.pass_obj
def statement_trend_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """The statements still standing, by the month they cover, the newest first."""
    since, until = report_period(context, since_text, until_text)
    found = statement_trend(context.database.connection, since=since, until=until)
    rows = [
        (
            item.month,
            str(item.statements),
            str(item.parties),
            format_cents(item.closing_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "STATEMENTS", "CUSTOMERS", "CLOSING"),
        csv_headers=("month", "statements", "customers", "closing"),
        empty=(
            f"no statement covers a period ending between {since.isoformat()} and "
            f"{until.isoformat()}"
        ),
        closing=(f"{len(found)} month(s) read, {found[0].month} the newest",) if found else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "months": [item.payload() for item in found],
        },
    )
