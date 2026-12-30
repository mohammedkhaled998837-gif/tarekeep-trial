"""What the pool lost each month, and what it cost."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.loss_months import loss_months, worst_month
from tarekeep.money import format_cents

DEFAULT_MONTHS = 6


@reports.command("loss-months")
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
def loss_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Containers that left the pool each month, and what their deposit cost."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
    found = loss_months(context.database.connection, until=until, months=months)
    rows = [
        (
            item.month,
            str(item.movements),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("MONTH", "MOVEMENTS", "CONTAINERS", "COST"), rows))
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
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "quantity": sum(item.quantity for item in found),
        "value_cents": sum(item.value_cents for item in found),
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "movements", "containers", "cost_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
