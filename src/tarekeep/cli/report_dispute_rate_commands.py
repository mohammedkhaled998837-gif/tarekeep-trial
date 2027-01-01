"""How often a customer argues with their statement."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.dispute_rate import dispute_rates


@reports.command("dispute-rate")
@period_options("First day a statement was issued.")
@csv_option
@click.pass_obj
def dispute_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Disputes against statements issued, per customer, the highest rate first."""
    since, until = report_period(context, since_text, until_text)
    found = dispute_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.statements),
            str(item.disputed),
            f"{item.percent:.1f}%",
        )
        for item in found
    ]
    disputed = sum(item.disputed for item in found)
    issued = sum(item.statements for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "STATEMENTS", "DISPUTED", "RATE"),
        csv_headers=("party", "name", "statements", "disputed", "percent"),
        empty=f"no statement was issued between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{disputed} of {issued} statement(s) argued with",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "statements": issued,
            "disputed": disputed,
            "parties": [item.payload() for item in found],
        },
    )
