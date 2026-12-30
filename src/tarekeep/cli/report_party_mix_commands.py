"""What each customer is actually holding, type by type."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.party_mix import party_mix
from tarekeep.money import format_cents


@reports.command("party-mix")
@click.option(
    "--min",
    "min_text",
    default="0",
    show_default=True,
    help="Only the customers holding at least this many containers.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def party_mix_report(context: AppContext, min_text: str, out_path: str | None) -> None:
    """Each customer's stock split by container type, the biggest holder first."""
    floor = int(min_text)
    found = tuple(item for item in party_mix(context.database.connection) if item.quantity >= floor)
    rows = [
        (item.party_code, item.party_name, str(item.quantity), format_cents(item.value_cents))
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "CONTAINERS", "DEPOSIT"), rows))
    if not rows:
        lines.append("no customer is holding stock")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} customer(s) hold {sum(i.quantity for i in found)} container(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit"
        )
        widest = max(found, key=lambda item: len(item.lines))
        lines.append(f"widest mix: {widest.party_code} on {len(widest.lines)} type(s)")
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
