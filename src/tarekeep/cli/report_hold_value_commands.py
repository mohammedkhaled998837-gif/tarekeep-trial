"""What the open promises are holding back from the shelf."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.hold_value import hold_values
from tarekeep.money import format_cents


@reports.command("hold-value")
@click.option("--as-of", "as_of_text", default=None, help="The day to price on; today.")
@csv_option
@click.pass_obj
def hold_value_report(context: AppContext, as_of_text: str | None, out_path: str | None) -> None:
    """Open promises per type with what they hold, the most stock first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = hold_values(context.database.connection, on=on)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.promises),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "PROMISES", "HELD", "VALUE"),
        csv_headers=("type", "name", "promises", "held", "value"),
        empty=f"no promise stands open on {on.isoformat()}",
        closing=(
            f"{sum(i.quantity for i in found)} container(s) spoken for, "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit",
        ),
        payload={
            "as_of": on.isoformat(),
            "quantity": sum(item.quantity for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "types": [item.payload() for item in found],
        },
    )
