"""What the book owed at each month end, split by container type."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import months_option, trend_end, trend_until
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.deposit_months import deposit_months
from tarekeep.money import format_cents


@reports.command("deposit-months")
@months_option()
@trend_until
@csv_option
@click.pass_obj
def deposit_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Deposit owed at each of the last month ends, split by type."""
    until = trend_end(context, until_text, months)
    found = deposit_months(context.database.connection, until=until, months=months)
    rows = [
        (item.month, item.type_code, str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    lines: list[str] = []
    for month in dict.fromkeys(item.month for item in found):
        worth = sum(item.value_cents for item in found if item.month == month)
        if lines:
            lines.append("")
        lines.append(f"{month}  {format_cents(worth)} owed")
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "TYPE", "CONTAINERS", "VALUE"),
        csv_headers=("month", "type", "containers", "value"),
        empty=f"nothing was owed at the end of the last {months} month(s)",
        closing=lines,
        payload={
            "until": until.isoformat(),
            "months": months,
            "rows": [item.payload() for item in found],
        },
    )
