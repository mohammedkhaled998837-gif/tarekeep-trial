"""How much of each container type is out working."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.type_utilisation import utilisation
from tarekeep.errors import InputError

FULL_SHARE = 100


@reports.command("utilisation")
@click.option(
    "--under",
    "under_percent",
    type=int,
    default=None,
    help="Only the types working less than this share of their containers.",
)
@csv_option
@click.pass_obj
def utilisation_report(
    context: AppContext, under_percent: int | None, out_path: str | None
) -> None:
    """The split of each type between out with customers, on site and in repair."""
    if under_percent is not None and not 0 <= under_percent <= FULL_SHARE:
        raise InputError(
            "under must be a percentage between 0 and 100",
            code="input.percent_out_of_range",
            under=under_percent,
        )
    found = utilisation(context.database.connection)
    if under_percent is not None:
        found = [item for item in found if item.share_out * FULL_SHARE < under_percent]
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.out_with_parties),
            str(item.on_site),
            str(item.in_repair),
            str(item.total),
            f"{item.share_out * FULL_SHARE:.0f}%",
        )
        for item in found
    ]
    if found:
        working = sum(item.out_with_parties for item in found)
        total = sum(item.total for item in found)
        summary = (
            f"{working} of {total} container(s) out working, "
            f"{FULL_SHARE * working / total:.0f}% of the pool"
            if total
            else "nothing in the pool"
        )
    else:
        summary = "every type is working its share"
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "OUT", "ON SITE", "REPAIR", "TOTAL", "WORKING"),
        csv_headers=("type", "name", "out", "on_site", "repair", "total", "share_out"),
        closing=(summary,),
        payload={
            "types": [item.payload() for item in found],
            "count": len(found),
        },
    )
