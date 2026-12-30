"""Which container types have not been counted lately."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.count_coverage import count_coverage


@reports.command("count-coverage")
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the types not counted for at least this many days.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def count_coverage_report(
    context: AppContext, as_of_text: str | None, over_days: int | None, out_path: str | None
) -> None:
    """Every type with when it was last counted, the stalest first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = count_coverage(context.database.connection, on=on)
    if over_days is not None:
        stale = tuple(
            item
            for item in found
            if item.days_since(on) is None or (item.days_since(on) or 0) >= over_days
        )
        found = stale
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.counted),
            "-" if item.last_counted_on is None else item.last_counted_on.isoformat(),
            "-" if item.days_since(on) is None else str(item.days_since(on)),
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "COUNTS", "LAST COUNTED", "DAYS"), rows))
    if not rows:
        lines.append("no container type is on the book")
    else:
        never = [item for item in found if item.last_counted_on is None]
        lines.append("")
        lines.append(f"{len(found)} type(s), {len(never)} never counted, as of {on.isoformat()}")
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "never_counted": sum(1 for item in found if item.last_counted_on is None),
        "types": [item.payload(on) for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "counts", "last_counted", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
