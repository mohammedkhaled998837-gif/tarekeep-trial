"""What each customer has paid in and taken back out."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.deposit_balance import deposit_balances
from tarekeep.money import format_cents


@reports.command("deposit-balance")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def deposit_balance_report(context: AppContext, out_path: str | None) -> None:
    """Collected against refunded per customer over the whole book, the largest held first."""
    found = deposit_balances(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            format_cents(item.held_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "COLLECTED", "REFUNDED", "HELD"), rows))
    if not rows:
        lines.append("no deposit money has moved")
    else:
        lines.append("")
        lines.append(
            f"{format_cents(sum(i.held_cents for i in found))} held across {len(found)} customer(s)"
        )
    payload: dict[str, object] = {
        "count": len(found),
        "held_cents": sum(item.held_cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "collected", "refunded", "held"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
