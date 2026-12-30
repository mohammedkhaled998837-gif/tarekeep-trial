"""Customers holding stock with no label on them."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.unlabelled import unlabelled_holders
from tarekeep.money import format_cents


@reports.command("unlabelled")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def unlabelled_report(context: AppContext, out_path: str | None) -> None:
    """Customers holding stock with no label, the biggest holder first."""
    found = unlabelled_holders(context.database.connection)
    rows = [
        (item.party_code, item.party_name, str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "CONTAINERS", "DEPOSIT"), rows))
    if not rows:
        lines.append("every customer holding stock carries a label")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} unlabelled customer(s) hold "
            f"{sum(i.quantity for i in found)} container(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit"
        )
    payload: dict[str, object] = {
        "count": len(found),
        "quantity": sum(item.quantity for item in found),
        "value_cents": sum(item.value_cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "containers", "deposit"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
