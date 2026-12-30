"""How long the stock that came back had been out, month by month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.return_lag_months import return_lag_months


@reports.command("return-lag-months")
@click.option("--since", "since_text", required=True, help="First day a return landed.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def return_lag_months_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Returns by month, with the average days the containers had been out."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = return_lag_months(context.database.connection, since=since, until=until)
    rows = [
        (item.month, str(item.returns), str(item.quantity), str(item.average_days))
        for item in found
    ]
    lines = list(table(("MONTH", "RETURNS", "CONTAINERS", "AVERAGE DAYS"), rows))
    if not rows:
        lines.append(f"nothing came back between {since.isoformat()} and {until.isoformat()}")
    else:
        quantity = sum(item.quantity for item in found)
        weighted = sum(item.average_days * item.quantity for item in found)
        lines.append("")
        lines.append(
            f"{quantity} container(s) came back over {len(found)} month(s), "
            f"{0 if quantity == 0 else round(weighted / quantity)} day(s) on average"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month", "returns", "containers", "average_days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
