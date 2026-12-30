"""How far ahead customers make their promises."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.reservation_lead import reservation_leads


@reports.command("reservation-lead")
@click.option("--since", "since_text", required=True, help="First day a promise was made.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def reservation_lead_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises made in the period, the longest lead first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = reservation_leads(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.made_on.isoformat(),
            item.pickup_on.isoformat(),
            str(item.lead_days),
            str(item.quantity),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "MADE", "PICKUP", "LEAD DAYS", "QTY"), rows))
    if not rows:
        lines.append(f"no promise was made between {since.isoformat()} and {until.isoformat()}")
    else:
        average = sum(item.lead_days for item in found) / len(found)
        lines.append("")
        lines.append(
            f"{len(found)} promise(s), {average:.1f} day(s) ahead on average, "
            f"{found[0].lead_days} the longest"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "leads": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "made_on", "pickup_on", "lead_days", "quantity"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
