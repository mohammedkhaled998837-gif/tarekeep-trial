"""How many times the stock on the shelf went out."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.stock_turns import stock_turns


@reports.command("stock-turns")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def stock_turns_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Issues against the stock standing on site, per type, the most turns first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = stock_turns(context.database.connection, since=since, until=until)
    rows = [
        (item.type_code, item.type_name, str(item.issued), str(item.on_site), f"{item.turns:.2f}")
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "ISSUED", "ON SITE", "TURNS"), rows))
    if not rows:
        lines.append("no container type is on the book")
    else:
        lines.append("")
        lines.append(
            f"{sum(item.issued for item in found)} issued over "
            f"{since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "types": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "issued", "on_site", "turns"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
