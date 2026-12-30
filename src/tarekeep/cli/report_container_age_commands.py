"""The serials that have been in service longest."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.container_age import container_age


@reports.command("container-age")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the serials that have been in the pool at least this many days.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def container_age_report(
    context: AppContext, over_days: int | None, as_of_text: str | None, out_path: str | None
) -> None:
    """Serials still in service, the oldest first, with how long they have served."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = container_age(context.database.connection, on=on, over_days=over_days)
    rows = [
        (
            item.serial,
            item.type_code,
            item.state,
            item.acquired_on.isoformat(),
            str(item.age_days(on)),
        )
        for item in found
    ]
    lines = list(table(("SERIAL", "TYPE", "STATE", "ACQUIRED", "DAYS"), rows))
    if not rows:
        lines.append("no serial is in service")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} serial(s) in service, oldest {found[0].serial} at "
            f"{found[0].age_days(on)} day(s)"
        )
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "serials": [item.payload(on) for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("serial", "type", "state", "acquired", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
