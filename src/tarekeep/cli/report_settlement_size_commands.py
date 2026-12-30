"""How large a payment each customer makes."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.settlement_size import settlement_sizes
from tarekeep.money import format_cents


@reports.command("settlement-size")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def settlement_size_report(context: AppContext, out_path: str | None) -> None:
    """Each customer's receipts with the smallest, largest and average, biggest average first."""
    found = settlement_sizes(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.receipts),
            format_cents(item.smallest_cents),
            format_cents(item.largest_cents),
            format_cents(item.average_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "RECEIPTS", "SMALLEST", "LARGEST", "AVERAGE"), rows))
    if not rows:
        lines.append("no deposit money has moved")
    else:
        lines.append("")
        lines.append(
            f"{sum(i.receipts for i in found)} receipt(s) from {len(found)} customer(s), "
            f"{format_cents(sum(i.total_cents for i in found))} in total"
        )
    payload: dict[str, object] = {
        "count": len(found),
        "total_cents": sum(item.total_cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "receipts", "smallest", "largest", "average"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
