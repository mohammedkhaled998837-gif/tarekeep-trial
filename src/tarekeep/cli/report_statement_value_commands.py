"""What a period's statements said, added up."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_value import statement_value
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("statement-value")
@click.option("--from", "from_text", required=True, help="First day statements were issued.")
@click.option("--to", "to_text", required=True, help="Last day statements were issued.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_value_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """The money the period's statements carry, per customer and in total."""
    since = parse_iso_date(from_text, field="from")
    until = parse_iso_date(to_text, field="to")
    if since > until:
        raise InputError("from is after to", code="input.range_backwards")
    reading = statement_value(context.database.connection, since=since, until=until)
    rows = [
        (
            code,
            name,
            str(count),
            format_cents(closing),
            format_cents(forfeited),
        )
        for code, name, count, closing, forfeited in reading.rows
    ]
    totals = reading.totals
    lines = list(table(("PARTY", "NAME", "ISSUED", "CLOSING", "FORFEITED"), rows))
    lines.append("")
    lines.append(f"opening   {format_cents(totals.opening_cents)}")
    lines.append(f"charged   {format_cents(totals.charged_cents)}")
    lines.append(f"refunded  {format_cents(totals.refunded_cents)}")
    lines.append(f"forfeited {format_cents(totals.forfeited_cents)}")
    lines.append(f"closing   {format_cents(totals.closing_cents)}")
    payload: dict[str, object] = reading.payload()
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "issued", "closing", "forfeited"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
