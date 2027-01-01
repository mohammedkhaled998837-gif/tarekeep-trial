"""What each container type earned in deposit, month by month."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import period_options, report_period
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.container_types import require_type
from tarekeep.domain.months import biggest_fall, month_totals
from tarekeep.domain.type_months import type_months
from tarekeep.money import format_cents


@reports.command("type-months")
@period_options("First day of the stretch.")
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@csv_option
@click.pass_obj
def type_months_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    type_reference: str | None,
    out_path: str | None,
) -> None:
    """Deposit charged per type per month, the newest month first."""
    connection = context.database.connection
    since, until = report_period(context, since_text, until_text)
    type_id = None if type_reference is None else require_type(connection, type_reference).id
    found = type_months(connection, since=since, until=until, type_id=type_id)
    rows = [
        (
            item.month,
            item.type_code,
            item.type_name,
            str(item.issues),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    totals = month_totals((row.month, row.value_cents) for row in found)
    lines = [f"{month}  {format_cents(cents)} charged" for month, cents in totals]
    if found:
        fall = biggest_fall((row.month, row.type_code, row.value_cents) for row in found)
        if fall is not None:
            code, now_cents, before_cents = fall
            lines.append(
                f"biggest fall: {code} from {format_cents(before_cents)} "
                f"to {format_cents(now_cents)}"
            )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("MONTH", "TYPE", "NAME", "ISSUES", "CONTAINERS", "CHARGED"),
        csv_headers=("month", "type", "name", "issues", "containers", "charged"),
        empty=f"nothing was issued between {since.isoformat()} and {until.isoformat()}",
        closing=lines,
        payload={
            "since": since.isoformat(),
            "until": until.isoformat(),
            "charged_cents": sum(item.value_cents for item in found),
            "months": [{"month": month, "charged_cents": cents} for month, cents in totals],
            "rows": [item.payload() for item in found],
        },
    )
