"""How many customers sat past their cap at each month end."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.cap_months import cap_months
from tarekeep.money import format_cents


@reports.command("cap-months")
@months_option()
@trend_until
@csv_option
@click.pass_obj
def cap_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Customers past their cap at each month end, the furthest past named."""
    until = trend_end(context, until_text, months)
    found = cap_months(context.database.connection, until=until, months=months)
    rows = [
        (
            item.month,
            str(item.parties),
            format_cents(item.over_cents),
            "-" if item.worst_code is None else item.worst_code,
            format_cents(item.worst_over_cents),
        )
        for item in found
    ]
    lines = []
    if not any(item.parties for item in found):
        lines.append(f"no customer was past their cap in the last {months} month(s)")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "PARTIES", "OVER IN TOTAL", "WORST", "WORST OVER"),
        csv_headers=("month", "parties", "over", "worst", "worst_over"),
        footer=lines,
        payload={
            "until": until.isoformat(),
            "months": months,
            "points": [item.payload() for item in found],
        },
    )
