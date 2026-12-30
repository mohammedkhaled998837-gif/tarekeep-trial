"""Which customers a period's statements never reached."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_coverage import uncovered_parties
from tarekeep.errors import InputError


@reports.command("statement-coverage")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_coverage(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """The customers who traded in a period and have no statement covering it."""
    period_start = parse_iso_date(from_text, field="from")
    period_end = parse_iso_date(to_text, field="to")
    if period_start > period_end:
        raise InputError("from is after to", code="input.range_backwards")
    found = uncovered_parties(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    rows = [
        (item.party_code, item.party_name, str(item.movements), str(item.quantity))
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "MOVEMENTS", "CONTAINERS"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} customer(s) traded in the period with no statement covering it"
        if found
        else "every customer who traded in the period has a statement for it"
    )
    payload: dict[str, object] = {
        "since": period_start.isoformat(),
        "until": period_end.isoformat(),
        "parties": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path, headers=("party", "name", "movements", "containers"), rows=rows
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
