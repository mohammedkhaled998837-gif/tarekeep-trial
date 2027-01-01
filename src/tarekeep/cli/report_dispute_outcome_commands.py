"""How the statement disputes were decided."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.dispute_outcomes import dispute_outcomes
from tarekeep.money import format_cents


@reports.command("dispute-outcomes")
@period_options("First day the disputes were decided.")
@csv_option
@click.pass_obj
def dispute_outcome_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Disputes decided in the period, counted by how they went, with the money behind them."""
    since, until = report_period(context, since_text, until_text)
    reading = dispute_outcomes(context.database.connection, since=since, until=until)
    rows = [
        (
            item.status,
            str(item.disputes),
            str(item.parties),
            format_cents(item.value_cents),
        )
        for item in reading.outcomes
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("OUTCOME", "DISPUTES", "PARTIES", "STATEMENT VALUE"),
        csv_headers=("outcome", "disputes", "parties", "value"),
        empty=f"no dispute was decided between {since.isoformat()} and {until.isoformat()}",
        closing=(
            f"{reading.decided} decision(s), {format_cents(reading.value_cents)} of statements "
            f"over {since.isoformat()}..{until.isoformat()}",
        ),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "decided": reading.decided,
            "value_cents": reading.value_cents,
            "outcomes": [item.payload() for item in reading.outcomes],
        },
    )
