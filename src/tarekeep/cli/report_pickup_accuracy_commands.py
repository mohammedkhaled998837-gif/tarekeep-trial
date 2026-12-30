"""Whether the crates left on the day the customer promised."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.pickup_accuracy import pickup_accuracy


@reports.command("pickup-accuracy")
@click.option("--since", "since_text", required=True, help="First day a promise was kept.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def pickup_accuracy_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises kept in the period, per customer, the latest collectors first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = pickup_accuracy(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.kept),
            str(item.on_time),
            f"{item.share_on_time * 100:.0f}%",
            str(item.total_late_days),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "KEPT", "ON TIME", "ON TIME %", "LATE DAYS"), rows))
    if not rows:
        lines.append(f"no promise was kept between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{sum(i.kept for i in found)} promise(s) kept, "
            f"{sum(i.on_time for i in found)} on the day promised"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "kept": sum(item.kept for item in found),
        "on_time": sum(item.on_time for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "kept", "on_time", "share_on_time", "late_days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
