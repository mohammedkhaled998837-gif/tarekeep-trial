"""The containers that have been out too long, named one by one."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.late_returns import late_returns
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("late-returns")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=30,
    show_default=True,
    help="Days out before a lot counts as late.",
)
@csv_option
@click.pass_obj
def late_returns_report(context: AppContext, over_days: int, out_path: str | None) -> None:
    """The lots that have been out with customers past the threshold, oldest first."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    connection = context.database.connection
    found = late_returns(connection, today=context.clock.now().date(), over_days=over_days)
    rows = [
        (
            item.party_code,
            item.type_code,
            str(item.quantity),
            item.issued_on.isoformat(),
            str(item.days_out),
            format_cents(item.value_cents),
            item.phone or item.email or "-",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "TYPE", "QTY", "ISSUED", "DAYS OUT", "VALUE", "REACH"),
        csv_headers=("party", "type", "quantity", "issued_on", "days_out", "value", "reach"),
        closing=(
            f"{len(found)} lot(s) late, {sum(item.quantity for item in found)} container(s) "
            f"worth {format_cents(sum(item.value_cents for item in found))}"
            if found
            else f"nothing has been out longer than {over_days} days",
        ),
        payload={
            "late": [item.payload() for item in found],
            "count": len(found),
            "quantity": sum(item.quantity for item in found),
            "value_cents": sum(item.value_cents for item in found),
        },
    )
