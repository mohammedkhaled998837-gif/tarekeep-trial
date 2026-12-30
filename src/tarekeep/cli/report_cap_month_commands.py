"""How many customers sat past their cap at each month end."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.cap_months import cap_months
from tarekeep.money import format_cents

DEFAULT_MONTHS = 6


@reports.command("cap-months")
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
def cap_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Customers past their cap at each month end, the furthest past named."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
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
    lines = list(table(("MONTH", "PARTIES", "OVER IN TOTAL", "WORST", "WORST OVER"), rows))
    if not any(item.parties for item in found):
        lines.append(f"no customer was past their cap in the last {months} month(s)")
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "parties", "over_cents", "worst", "worst_over_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
