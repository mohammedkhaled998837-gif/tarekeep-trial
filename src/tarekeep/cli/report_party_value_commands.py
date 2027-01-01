"""What each customer has been worth, read as a whole."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.party_value import party_values
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("party-value")
@click.option("--limit", type=int, default=20, show_default=True, help="How many to list.")
@click.option(
    "--min-movements",
    "min_movements",
    type=int,
    default=1,
    show_default=True,
    help="Skip customers with fewer movements than this.",
)
@csv_option
@click.pass_obj
def party_value(context: AppContext, limit: int, min_movements: int, out_path: str | None) -> None:
    """Each customer's whole record: containers handled, deposit taken, statements issued."""
    if limit < 0:
        raise InputError("limit cannot be negative", code="input.limit_negative")
    if min_movements < 0:
        raise InputError("min-movements cannot be negative", code="input.negative_count")
    connection = context.database.connection
    found = party_values(connection, limit=limit, min_movements=min_movements)
    rows = [
        (
            item.party_code,
            item.party_name,
            "-" if item.first_seen is None else item.first_seen.isoformat(),
            str(item.movements),
            str(item.containers_handled),
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            str(item.statements),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "NAME", "SINCE", "MOVES", "CONTAINERS", "IN", "BACK", "STATEMENTS"),
        csv_headers=("party", "name", "since", "moves", "containers", "in", "back", "statements"),
        closing=(
            f"{len(found)} customer(s), "
            f"{sum(item.containers_handled for item in found)} container(s) "
            f"handled and {format_cents(sum(item.net_cents for item in found))} of deposit kept"
            if found
            else "no customer has moved anything yet",
        ),
        payload={
            "parties": [item.payload() for item in found],
            "count": len(found),
            "containers_handled": sum(item.containers_handled for item in found),
            "net_cents": sum(item.net_cents for item in found),
        },
    )
