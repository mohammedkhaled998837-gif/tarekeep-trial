"""Accounts switched on and off, and types retired."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_turnover import party_turnover


@reports.command("turnover")
@period_options("First day of the period.")
@csv_option
@click.pass_obj
def turnover_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Accounts and types switched on or off in the period, the newest first."""
    since, until = report_period(context, since_text, until_text)
    found = party_turnover(context.database.connection, since=since, until=until)
    rows = [(item.action, item.entity_id, item.on.isoformat(), item.actor_name) for item in found]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SWITCH", "ENTITY", "DAY", "BY"),
        csv_headers=("action", "entity", "day", "actor"),
        empty=(
            f"nothing was switched on or off between {since.isoformat()} and {until.isoformat()}"
        ),
        closing=(f"{len(found)} switch(es) over {since.isoformat()}..{until.isoformat()}",),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "switches": [item.payload() for item in found],
        },
    )
