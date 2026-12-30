"""What kinds of change a period was made of."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.audit_kind_mix import audit_kind_mix


@reports.command("audit-kinds")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def audit_kind_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """The period's recorded changes by kind, the most frequent first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = audit_kind_mix(context.database.connection, since=since, until=until)
    rows = [(item.action, str(item.changes), str(item.actors)) for item in found]
    lines = list(table(("ACTION", "CHANGES", "ACTORS"), rows))
    if not rows:
        lines.append(f"nothing was recorded between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} kind(s) of change, {sum(item.changes for item in found)} in total"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "kinds": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("action", "changes", "actors"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
