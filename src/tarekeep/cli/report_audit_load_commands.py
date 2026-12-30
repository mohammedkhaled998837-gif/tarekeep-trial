"""How much the book changed each day."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.audit_load import audit_load


@reports.command("audit-load")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def audit_load_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Recorded changes day by day over the period, the busiest day first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = audit_load(context.database.connection, since=since, until=until)
    rows = [
        (item.on.isoformat(), str(item.changes), str(item.actors), str(item.kinds))
        for item in found
    ]
    lines = list(table(("DAY", "CHANGES", "ACTORS", "KINDS"), rows))
    if not rows:
        lines.append(f"nothing was recorded between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{sum(item.changes for item in found)} change(s) on "
            f"{len(found)} day(s), busiest {found[0].on.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "changes": sum(item.changes for item in found),
        "days": len(found),
        "days_detail": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("day", "changes", "actors", "kinds"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
