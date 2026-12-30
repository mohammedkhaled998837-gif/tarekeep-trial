"""How fast each customer pays once the statement is out."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.party_payment_speed import party_payment_speeds


@reports.command("party-payment-speed")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def party_payment_speed_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period, grouped by customer, the slowest average first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = party_payment_speeds(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.statements),
            str(item.paid),
            str(item.statements - item.paid),
            str(item.slowest_days),
            f"{item.average_days:.1f}",
        )
        for item in found
    ]
    lines = list(
        table(("PARTY", "NAME", "STATEMENTS", "PAID", "UNPAID", "SLOWEST", "AVERAGE"), rows)
    )
    if not rows:
        lines.append(f"no statement was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        slowest = found[0]
        lines.append("")
        lines.append(
            f"{len(found)} customer(s), {slowest.party_code} the slowest at "
            f"{slowest.average_days:.1f} day(s) on average"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "slowest_average": found[0].average_days if found else 0.0,
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "party",
                "name",
                "statements",
                "paid",
                "unpaid",
                "slowest_days",
                "average_days",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
