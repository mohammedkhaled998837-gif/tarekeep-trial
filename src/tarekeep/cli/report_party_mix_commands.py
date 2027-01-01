"""What each customer is actually holding, type by type."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_mix import party_mix
from tarekeep.money import format_cents


@reports.command("party-mix")
@click.option(
    "--min",
    "floor",
    type=click.IntRange(min=0),
    default=0,
    show_default=True,
    help="Only the customers holding at least this many containers.",
)
@csv_option
@click.pass_obj
def party_mix_report(context: AppContext, floor: int, out_path: str | None) -> None:
    """Each customer's stock split by container type, the biggest holder first."""
    found = tuple(item for item in party_mix(context.database.connection) if item.quantity >= floor)
    rows = [
        (item.party_code, item.party_name, str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    lines = []
    if found:
        lines.append(
            f"{len(found)} customer(s) hold {sum(i.quantity for i in found)} container(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit"
        )
        widest = max(found, key=lambda item: len(item.lines))
        lines.append(f"widest mix: {widest.party_code} on {len(widest.lines)} type(s)")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "CONTAINERS", "DEPOSIT"),
        csv_headers=("party", "name", "containers", "deposit"),
        empty="no customer is holding stock",
        closing=lines,
        payload={
            "count": len(found),
            "quantity": sum(item.quantity for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "parties": [item.payload() for item in found],
        },
    )
