"""Customers whose movements never got a statement."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.party_statement_gap import statement_gaps


@reports.command("party-statement-gap")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def party_statement_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Customers whose stock moved in the period with no statement over it, the busiest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = statement_gaps(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.party_name, str(item.movements), str(item.quantity))
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "MOVEMENTS", "QUANTITY"), rows))
    if not rows:
        lines.append(
            f"every customer who moved stock between {since.isoformat()} and "
            f"{until.isoformat()} has a statement over those days"
        )
    else:
        lines.append("")
        lines.append(
            f"{len(found)} customer(s) with {sum(item.movements for item in found)} movement(s) "
            "nobody was told about"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "parties": len(found),
        "movements": sum(item.movements for item in found),
        "gaps": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "movements", "quantity"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
