"""How long a customer waits for an answer on a statement."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.dispute_turnaround import dispute_turnaround


@reports.command("dispute-turnaround")
@period_options("First day a dispute was decided.")
@csv_option
@click.pass_obj
def dispute_turnaround_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """How long each customer waited for an answer, the slowest first."""
    since, until = report_period(context, since_text, until_text)
    found = dispute_turnaround(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.party_name, str(item.decided), f"{item.average_days:.1f}")
        for item in found
    ]
    decided = sum(item.decided for item in found)
    waited = sum(item.total_days for item in found)
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "DECIDED", "AVERAGE DAYS"),
        csv_headers=("party", "name", "decided", "average_days"),
        empty=f"no dispute was decided between {since.isoformat()} and {until.isoformat()}",
        closing=(f"{decided} decision(s) waited {waited / decided:.1f} day(s) on average",)
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "decided": decided,
            "parties": [item.payload() for item in found],
        },
    )
