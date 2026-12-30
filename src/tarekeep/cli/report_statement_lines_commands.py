"""What the issued statements charged, read by container type."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_lines_by_type import statement_lines_by_type
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("statement-lines")
@click.option("--from", "from_text", required=True, help="First day of the statements' period.")
@click.option("--to", "to_text", required=True, help="Last day of the statements' period.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_lines_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """The period's statement lines grouped by container type."""
    period_start = parse_iso_date(from_text, field="from")
    period_end = parse_iso_date(to_text, field="to")
    if period_start > period_end:
        raise InputError("from is after to", code="input.range_backwards")
    found = statement_lines_by_type(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.lines),
            str(item.quantity),
            format_cents(item.value_cents),
            str(item.parties),
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "LINES", "CONTAINERS", "VALUE", "PARTIES"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} type(s) on the period's statements, "
        f"{format_cents(sum(i.value_cents for i in found))} of deposit"
        if found
        else f"no statement covers {period_start.isoformat()}..{period_end.isoformat()}"
    )
    payload: dict[str, object] = {
        "since": period_start.isoformat(),
        "until": period_end.isoformat(),
        "types": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "lines", "containers", "value", "parties"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
