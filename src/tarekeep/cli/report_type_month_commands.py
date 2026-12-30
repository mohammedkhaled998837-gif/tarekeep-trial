"""What each container type earned in deposit, month by month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.container_types import require_type
from tarekeep.domain.months import biggest_fall, month_totals
from tarekeep.domain.type_months import type_months
from tarekeep.money import format_cents


@reports.command("type-months")
@click.option("--since", "since_text", required=True, help="First day of the stretch.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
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
    lines = list(table(("MONTH", "TYPE", "NAME", "ISSUES", "CONTAINERS", "CHARGED"), rows))
    if not rows:
        lines.append(f"nothing was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        for month, cents in month_totals((row.month, row.value_cents) for row in found):
            lines.append(f"{month}  {format_cents(cents)} charged")
        fall = biggest_fall((row.month, row.type_code, row.value_cents) for row in found)
        if fall is not None:
            code, now_cents, before_cents = fall
            lines.append(
                f"biggest fall: {code} from {format_cents(before_cents)} "
                f"to {format_cents(now_cents)}"
            )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "charged_cents": sum(item.value_cents for item in found),
        "months": [
            {"month": month, "charged_cents": cents}
            for month, cents in month_totals((row.month, row.value_cents) for row in found)
        ],
        "rows": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "type", "name", "issues", "containers", "charged_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
