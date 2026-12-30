"""Customers whose cash on the books is worth more than the stock they hold."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.party_credit import party_credits
from tarekeep.money import format_cents


@reports.command("party-credit")
@click.option("--on", "on_text", default=None, help="Day to read the book on; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def party_credit_report(context: AppContext, on_text: str | None, out_path: str | None) -> None:
    """Customers holding more cash with the depot than their stock carries, the largest first."""
    on = day_or_today(context, on_text, field="on")
    found = party_credits(context.database.connection, on=on)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.cash_cents),
            format_cents(item.owed_cents),
            format_cents(item.excess_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "CASH", "STOCK", "IN CREDIT"), rows))
    if not rows:
        lines.append(f"no customer is in credit on {on.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} customer(s) in credit, "
            f"{format_cents(sum(item.excess_cents for item in found))} held beyond the stock"
        )
    payload: dict[str, object] = {
        "on": on.isoformat(),
        "count": len(found),
        "excess_cents": sum(item.excess_cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "cash_cents", "owed_cents", "excess_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
