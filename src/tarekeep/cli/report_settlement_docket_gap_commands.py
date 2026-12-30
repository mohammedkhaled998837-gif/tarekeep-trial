"""Money that moved with no docket to match it against."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.settlement_docket_gap import settlement_docket_gaps
from tarekeep.money import format_cents


@reports.command("settlement-docket-gap")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def settlement_docket_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Receipts in the period with no docket written down, the most money first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = settlement_docket_gaps(context.database.connection, since=since, until=until)
    rows = [
        (item.party_code, item.party_name, str(item.receipts), format_cents(item.cents))
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "RECEIPTS", "MONEY"), rows))
    if not rows:
        lines.append(
            f"every receipt between {since.isoformat()} and {until.isoformat()} has a docket"
        )
    else:
        lines.append("")
        lines.append(
            f"{sum(item.receipts for item in found)} receipt(s) with no docket, "
            f"{format_cents(sum(item.cents for item in found))} to match"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "receipts": sum(item.receipts for item in found),
        "cents": sum(item.cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "receipts", "cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
