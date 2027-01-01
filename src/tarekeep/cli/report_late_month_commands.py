"""How much stock was sitting too long, month after month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.late_months import DEFAULT_OVER_DAYS, heaviest_month, late_months
from tarekeep.money import format_cents


@reports.command("late-months")
@months_option()
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=DEFAULT_OVER_DAYS,
    show_default=True,
    help="Days out before a lot counts as late.",
)
@trend_until
@csv_option
@click.pass_obj
def late_months_report(
    context: AppContext,
    months: int,
    over_days: int,
    until_text: str | None,
    out_path: str | None,
) -> None:
    """Stock that had been out too long at each of the last month ends."""
    until = trend_end(context, until_text, months)
    if over_days < 1:
        raise click.BadParameter(
            "a lot cannot be late before it goes out", param_hint="--over-days"
        )
    found = late_months(
        context.database.connection, until=until, months=months, over_days=over_days
    )
    rows = [
        (item.month, str(item.lots), str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    lines = []
    heaviest = heaviest_month(found)
    if heaviest is None:
        lines.append(f"nothing was out past {over_days} day(s) in the last {months} month(s)")
    else:
        lines.append("")
        lines.append(
            f"heaviest month end: {heaviest.month}, {heaviest.quantity} container(s) at "
            f"{format_cents(heaviest.value_cents)}"
        )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "LOTS", "CONTAINERS", "VALUE"),
        csv_headers=("month", "lots", "containers", "value"),
        footer=lines,
        payload={
            "until": until.isoformat(),
            "months": months,
            "over_days": over_days,
            "points": [item.payload() for item in found],
        },
    )
