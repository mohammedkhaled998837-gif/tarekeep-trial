"""Customers the depot cannot ring."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.contact_gaps import contact_gaps
from tarekeep.money import format_cents


@reports.command("contact-gaps")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def contact_gaps_report(context: AppContext, out_path: str | None) -> None:
    """The customers holding something with no phone and no email on file."""
    found = contact_gaps(context.database.connection, on=context.clock.now().date())
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.containers_out),
            format_cents(item.value_cents),
            format_cents(item.cash_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "OUT", "VALUE", "CASH"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} customer(s) holding stock or cash with no way to reach them"
        if found
        else "every customer holding something can be reached"
    )
    payload: dict[str, object] = {
        "parties": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("party", "name", "out", "value", "cash"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
