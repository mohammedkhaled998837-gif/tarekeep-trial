"""How often a customer argues with their statement."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.dispute_rate import dispute_rates


@reports.command("dispute-rate")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def dispute_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Disputes against statements issued, per customer, the highest rate first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = dispute_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.statements),
            str(item.disputed),
            f"{item.percent:.1f}%",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "STATEMENTS", "DISPUTED", "RATE"), rows))
    if not rows:
        lines.append(f"no statement was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        disputed = sum(item.disputed for item in found)
        issued = sum(item.statements for item in found)
        lines.append("")
        lines.append(f"{disputed} of {issued} statement(s) argued with")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "statements": sum(item.statements for item in found),
        "disputed": sum(item.disputed for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "statements", "disputed", "percent"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
