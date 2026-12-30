"""Deposit prices that moved in a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.rate_changes import rate_changes
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("rate-changes")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def rate_changes_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """Every deposit price that took effect in the period, with what was issued at it."""
    since = parse_iso_date(from_text, field="from")
    until = parse_iso_date(to_text, field="to")
    if since > until:
        raise InputError("from is after to", code="input.range_backwards")
    found = rate_changes(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.effective_from.isoformat(),
            "-" if item.previous_cents is None else format_cents(item.previous_cents),
            format_cents(item.new_cents),
            format_cents(item.change_cents),
            str(item.issued_after),
            str(item.quantity_after),
        )
        for item in found
    ]
    lines = list(table(("TYPE", "FROM", "WAS", "NOW", "MOVED", "LOTS", "CONTAINERS"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} price(s) changed in the period"
        if found
        else "no deposit price changed in the period"
    )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "changes": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "from", "was", "now", "moved", "lots", "containers"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
