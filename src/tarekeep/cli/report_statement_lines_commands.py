"""What the issued statements charged, read by container type."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import from_to
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_lines_by_type import statement_lines_by_type
from tarekeep.money import format_cents


@reports.command("statement-lines")
@click.option("--from", "from_text", required=True, help="First day of the statements' period.")
@click.option("--to", "to_text", required=True, help="Last day of the statements' period.")
@csv_option
@click.pass_obj
def statement_lines_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None
) -> None:
    """The period's statement lines grouped by container type."""
    period_start, period_end = from_to(from_text, to_text)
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
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "LINES", "CONTAINERS", "VALUE", "PARTIES"),
        csv_headers=("type", "name", "lines", "containers", "value", "parties"),
        closing=(
            f"{len(found)} type(s) on the period's statements, "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit"
            if found
            else f"no statement covers {period_start.isoformat()}..{period_end.isoformat()}",
        ),
        payload={
            "since": period_start.isoformat(),
            "until": period_end.isoformat(),
            "types": [item.payload() for item in found],
            "count": len(found),
        },
    )
