"""How much of each container type is out working."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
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
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
    lines = list(table(("TYPE", "NAME", "OUT", "ON SITE", "REPAIR", "TOTAL", "WORKING"), rows))
    lines.append("")
    if found:
        working = sum(item.out_with_parties for item in found)
        total = sum(item.total for item in found)
        lines.append(
            f"{working} of {total} container(s) out working, "
            f"{FULL_SHARE * working / total:.0f}% of the pool"
            if total
            else "nothing in the pool"
        )
    else:
        lines.append("every type is working its share")
    payload: dict[str, object] = {
        "types": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "out", "on_site", "repair", "total", "share_out"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
