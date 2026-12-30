"""What the book owed at each month end, split by container type."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.deposit_months import deposit_months
from tarekeep.money import format_cents

DEFAULT_MONTHS = 6


@reports.command("deposit-months")
@click.option(
    "--months",
    "months",
    type=int,
    default=DEFAULT_MONTHS,
    show_default=True,
    help="How many months back to read.",
)
@click.option(
    "--until", "until_text", default=None, help="Day to read back from; today by default."
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def deposit_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Deposit owed at each of the last month ends, split by type."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
    found = deposit_months(context.database.connection, until=until, months=months)
    rows = [
        (item.month, item.type_code, str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    lines = list(table(("MONTH", "TYPE", "CONTAINERS", "VALUE"), rows))
    if not rows:
        lines.append(f"nothing was owed at the end of the last {months} month(s)")
    else:
        for month in dict.fromkeys(item.month for item in found):
            worth = sum(item.value_cents for item in found if item.month == month)
            lines.append("")
            lines.append(f"{month}  {format_cents(worth)} owed")
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "rows": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "type", "containers", "value_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
