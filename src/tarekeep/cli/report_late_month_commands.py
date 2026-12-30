"""How much stock was sitting too long, month after month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.late_months import DEFAULT_OVER_DAYS, heaviest_month, late_months
from tarekeep.money import format_cents

DEFAULT_MONTHS = 6


@reports.command("late-months")
@click.option(
    "--months",
    "months",
    type=int,
    default=DEFAULT_MONTHS,
    show_default=True,
    help="How many months back to read.",
)
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=DEFAULT_OVER_DAYS,
    show_default=True,
    help="Days out before a lot counts as late.",
)
@click.option(
    "--until", "until_text", default=None, help="Day to read back from; today by default."
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def late_months_report(
    context: AppContext,
    months: int,
    over_days: int,
    until_text: str | None,
    out_path: str | None,
) -> None:
    """Stock that had been out too long at each of the last month ends."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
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
    lines = list(table(("MONTH", "LOTS", "CONTAINERS", "VALUE"), rows))
    heaviest = heaviest_month(found)
    if heaviest is None:
        lines.append(f"nothing was out past {over_days} day(s) in the last {months} month(s)")
    else:
        lines.append("")
        lines.append(
            f"heaviest month end: {heaviest.month}, {heaviest.quantity} container(s) at "
            f"{format_cents(heaviest.value_cents)}"
        )
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "over_days": over_days,
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "lots", "containers", "value_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
