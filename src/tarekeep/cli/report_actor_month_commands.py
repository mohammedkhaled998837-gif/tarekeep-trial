"""Who recorded what, month by month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, require_months
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.actor_months import actor_months, month_signers

DEFAULT_MONTHS = 6


@reports.command("actor-months")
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
def actor_months_report(
    context: AppContext, months: int, until_text: str | None, out_path: str | None
) -> None:
    """Changes each actor signed, month by month, the busiest month first."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
    found = actor_months(context.database.connection, until=until, months=months)
    rows = [(item.month, item.actor_name, str(item.events)) for item in found]
    lines = list(table(("MONTH", "ACTOR", "CHANGES"), rows))
    if not rows:
        lines.append(f"nobody signed a change in the last {months} month(s)")
    else:
        lines.append("")
        for month in month_signers(found):
            lines.append(f"{month.month}  {month.events} change(s) by {month.signers} person(s)")
    payload: dict[str, object] = {
        "until": until.isoformat(),
        "months": months,
        "months_totalled": [item.payload() for item in month_signers(found)],
        "rows": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("month", "actor", "events"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
