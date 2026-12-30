"""How the period's statements reached the customers."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.delivery_methods import deliveries_by_method


@reports.command("delivery-methods")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def delivery_method_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements handed over in the period, counted by the way they went out."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    reading = deliveries_by_method(context.database.connection, since=since, until=until)
    rows = [
        (
            method.method,
            str(method.deliveries),
            str(method.parties),
            str(method.statements),
            f"{reading.share(method) * 100:.0f}%",
        )
        for method in reading.methods
    ]
    lines = list(table(("WAY OUT", "HANDOVERS", "PARTIES", "STATEMENTS", "SHARE"), rows))
    if not rows:
        lines.append(
            f"no statement was handed over between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        lines.append("")
        lines.append(f"{reading.total} handover(s) over {since.isoformat()}..{until.isoformat()}")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "total": reading.total,
        "methods": [
            {
                **method.payload(),
                "share": round(reading.share(method), 4),
            }
            for method in reading.methods
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("method", "deliveries", "parties", "statements", "share"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
