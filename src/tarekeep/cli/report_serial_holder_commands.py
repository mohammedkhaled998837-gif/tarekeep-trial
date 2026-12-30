"""Which customers are holding the serial-tracked containers."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.serial_holders import serial_holders
from tarekeep.money import format_cents


@reports.command("serial-holders")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def serial_holder_report(context: AppContext, out_path: str | None) -> None:
    """Serials out with customers, by customer and type, the most first."""
    found = serial_holders(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.type_code,
            str(item.serials),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "TYPE", "SERIALS", "VALUE"), rows))
    if not rows:
        lines.append("no serial-tracked container is out with a customer")
    else:
        lines.append("")
        lines.append(
            f"{sum(i.serials for i in found)} serial(s) out across {len(found)} line(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit"
        )
    payload: dict[str, object] = {
        "serials": sum(item.serials for item in found),
        "value_cents": sum(item.value_cents for item in found),
        "holders": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "type", "serials", "value_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
