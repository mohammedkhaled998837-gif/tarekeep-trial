"""What the stock on the shelf was worth at each month end."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.value_trend import value_trend
from tarekeep.money import format_cents


@reports.command("value-trend")
@click.option(
    "--months", type=int, default=6, show_default=True, help="How many month ends to read."
)
@click.option("--as-of", "as_of_text", default=None, help="The last day to read; today.")
@csv_option
@click.pass_obj
def value_trend_report(
    context: AppContext, months: int, as_of_text: str | None, out_path: str | None
) -> None:
    """What the stock out was worth in deposit at each of the last month ends."""
    on = day_or_today(context, as_of_text, field="as-of")
    points = value_trend(context.database.connection, upto=on, months=months)
    rows = [
        (point.on.isoformat(), str(point.quantity), format_cents(point.value_cents))
        for point in points
    ]
    lines = []
    if points:
        first, last = points[0], points[-1]
        lines.append(
            f"{format_cents(first.value_cents)} on {first.on.isoformat()} to "
            f"{format_cents(last.value_cents)} on {last.on.isoformat()}"
        )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH END", "CONTAINERS OUT", "VALUE"),
        csv_headers=("month_end", "quantity", "value"),
        empty="nothing to read",
        closing=lines,
        payload={
            "as_of": on.isoformat(),
            "months": months,
            "points": [
                {**point.payload(), "value": format_cents(point.value_cents)} for point in points
            ],
        },
    )
