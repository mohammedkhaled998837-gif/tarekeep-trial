"""The serials that have been in service longest."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.container_age import container_age


@reports.command("container-age")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the serials that have been in the pool at least this many days.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@csv_option
@click.pass_obj
def container_age_report(
    context: AppContext, over_days: int | None, as_of_text: str | None, out_path: str | None
) -> None:
    """Serials still in service, the oldest first, with how long they have served."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = container_age(context.database.connection, on=on, over_days=over_days)
    rows = [
        (
            item.serial,
            item.type_code,
            item.state,
            item.acquired_on.isoformat(),
            str(item.age_days(on)),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SERIAL", "TYPE", "STATE", "ACQUIRED", "DAYS"),
        csv_headers=("serial", "type", "state", "acquired", "days"),
        empty="no serial is in service",
        closing=(
            f"{len(found)} serial(s) in service, oldest {found[0].serial} at "
            f"{found[0].age_days(on)} day(s)",
        )
        if found
        else (),
        payload={
            "as_of": on.isoformat(),
            "count": len(found),
            "serials": [item.payload(on) for item in found],
        },
    )
