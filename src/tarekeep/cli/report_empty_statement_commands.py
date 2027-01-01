"""Statements issued with nothing on them."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.empty_statements import empty_statements


@reports.command("empty-statements")
@period_options("First day a statement was issued.")
@csv_option
@click.pass_obj
def empty_statement_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period with no line on them, the newest period first."""
    since, until = report_period(context, since_text, until_text)
    found = empty_statements(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            item.status,
            "yes" if item.delivered else "no",
        )
        for item in found
    ]
    delivered = sum(1 for item in found if item.delivered)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "PERIOD", "STATUS", "DELIVERED"),
        csv_headers=("party", "name", "period", "status", "delivered"),
        empty=(
            f"every statement issued between {since.isoformat()} and {until.isoformat()} "
            "carried a line"
        ),
        closing=(f"{len(found)} empty statement(s), {delivered} already handed over",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "delivered": delivered,
            "statements": [item.payload() for item in found],
        },
    )
