"""Entries written down days after the day they happened."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.movement_lag import movement_lag


@reports.command("movement-lag")
@period_options("First day of the period.")
@click.option(
    "--min-days",
    "min_days",
    type=int,
    default=1,
    show_default=True,
    help="Only the entries written at least this many days after the day they happened.",
)
@csv_option
@click.pass_obj
def movement_lag_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    min_days: int,
    out_path: str | None,
) -> None:
    """Movements written late, the latest entry first."""
    since, until = report_period(context, since_text, until_text)
    found = movement_lag(context.database.connection, since=since, until=until, minimum=min_days)
    rows = [
        (
            item.movement_id,
            item.kind,
            item.type_code,
            item.occurred_on.isoformat(),
            item.recorded_on.isoformat(),
            str(item.days),
            item.actor_name,
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MOVEMENT", "KIND", "TYPE", "HAPPENED", "WRITTEN", "DAYS", "BY"),
        csv_headers=("movement", "kind", "type", "occurred_on", "recorded_on", "days", "actor"),
        empty=(
            f"every entry in {since.isoformat()}..{until.isoformat()} was written the day it "
            "happened"
        ),
        closing=(
            f"{len(found)} late entry(ies), {found[0].days} day(s) the worst, over "
            f"{since.isoformat()}..{until.isoformat()}",
        )
        if found
        else (),
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "count": len(found),
            "worst_days": found[0].days if found else 0,
            "entries": [item.payload() for item in found],
        },
    )
