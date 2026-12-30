"""Customers charged less than the list rate, and what that costs."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.rate_discount import rate_discounts
from tarekeep.money import format_cents


@reports.command("rate-discount")
@click.option("--on", "on_text", default=None, help="Day to read the book on; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def rate_discount_report(context: AppContext, on_text: str | None, out_path: str | None) -> None:
    """Stock still out at less than the list rate, the biggest gap first."""
    on = day_or_today(context, on_text, field="on")
    found = rate_discounts(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.type_code,
            str(item.quantity),
            format_cents(item.rate_cents),
            format_cents(item.list_cents),
            format_cents(item.gap_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "TYPE", "QUANTITY", "RATE", "LIST", "GAP"), rows))
    if not rows:
        lines.append(f"nothing is out below the list rate on {on.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} line(s) below the list rate, "
            f"{format_cents(sum(item.gap_cents for item in found))} the difference on the stock out"
        )
    payload: dict[str, object] = {
        "on": on.isoformat(),
        "count": len(found),
        "gap_cents": sum(item.gap_cents for item in found),
        "lines": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "type", "quantity", "rate_cents", "list_cents", "gap_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
