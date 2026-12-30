"""What the promises nobody collected were worth holding."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.no_show_cost import no_show_costs
from tarekeep.money import format_cents


@reports.command("no-show-cost")
@click.option("--since", "since_text", required=True, help="First day a promise lapsed.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def no_show_cost_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Lapsed promises per type with what they held, the most stock first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = no_show_costs(context.database.connection, since=since, until=until)
    rows = [
        (
            item.type_code,
            item.type_name,
            str(item.lapsed),
            str(item.quantity),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "LAPSED", "HELD", "VALUE"), rows))
    if not rows:
        lines.append(f"no promise lapsed between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{sum(i.lapsed for i in found)} lapsed promise(s) held "
            f"{sum(i.quantity for i in found)} container(s), "
            f"{format_cents(sum(i.value_cents for i in found))} of deposit"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "quantity": sum(item.quantity for item in found),
        "value_cents": sum(item.value_cents for item in found),
        "types": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "lapsed", "held", "value"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
