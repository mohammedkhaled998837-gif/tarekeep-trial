"""What the pool lost each month, and what it cost."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.loss_months import loss_months, worst_month
from tarekeep.money import format_cents


@reports.command("loss-months")
@months_option()
@trend_until
@csv_option
@click.pass_obj
def loss_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Containers that left the pool each month, and what their deposit cost."""
    until = trend_end(context, until_text, months)
    found = loss_months(context.database.connection, until=until, months=months)
    rows = [
        (
            item.month,
            str(item.movements),
            str(item.lost),
            str(item.damaged),
            str(item.scrapped),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = []
    worst = worst_month(found)
    if worst is None:
        lines.append(f"nothing left the pool in the last {months} month(s)")
    else:
        lines.append("")
        lines.append(
            f"worst month: {worst.month}, {worst.quantity} container(s) at "
            f"{format_cents(worst.value_cents)}"
        )
        lines.append(
            f"{sum(item.quantity for item in found)} container(s) over the stretch, "
            f"{format_cents(sum(item.value_cents for item in found))}"
        )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "MOVEMENTS", "LOST", "DAMAGED", "SCRAPPED", "GONE", "FORFEITED"),
        csv_headers=(
            "month",
            "movements",
            "lost",
            "damaged",
            "scrapped",
            "containers",
            "forfeited",
        ),
        footer=lines,
        payload={
            "until": until.isoformat(),
            "months": months,
            "quantity": sum(item.quantity for item in found),
            "value_cents": sum(item.value_cents for item in found),
            "points": [item.payload() for item in found],
        },
    )
