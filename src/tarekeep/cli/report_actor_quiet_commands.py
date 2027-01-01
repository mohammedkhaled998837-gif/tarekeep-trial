"""Actors nobody has heard from."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.actor_quiet import quiet_actors


@reports.command("quiet-actors")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the actors who have recorded nothing for at least this many days.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@csv_option
@click.pass_obj
def quiet_actor_report(
    context: AppContext, over_days: int | None, as_of_text: str | None, out_path: str | None
) -> None:
    """Every actor with the last thing they recorded, the silent ones first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = quiet_actors(context.database.connection, over_days=over_days, on=on)
    rows = [
        (
            item.actor_name,
            item.role,
            "yes" if item.active else "no",
            "-" if item.last_on is None else item.last_on.isoformat(),
            "-" if item.days_since(on) is None else str(item.days_since(on)),
            str(item.records),
        )
        for item in found
    ]
    silent = [item for item in found if item.records == 0]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("ACTOR", "ROLE", "ACTIVE", "LAST RECORD", "DAYS", "RECORDS"),
        csv_headers=("actor", "role", "active", "last_record", "days", "records"),
        empty="every actor has recorded something recently",
        closing=(f"{len(found)} actor(s), {len(silent)} who never recorded anything",),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "silent": len(silent),
            "actors": [item.payload(on) for item in found],
        },
    )
