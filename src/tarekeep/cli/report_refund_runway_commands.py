"""How long the deposit in hand would take to pay back."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.refund_runway import refund_runways
from tarekeep.money import format_cents


@reports.command("refund-runway")
@click.option("--since", "since_text", required=True, help="First day refunds are counted from.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def refund_runway_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Deposit held per customer against the refund pace, the shortest runway first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = refund_runways(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.held_cents),
            format_cents(item.refunded_cents),
            format_cents(item.pace_cents),
            str(item.runway_days) if item.runway_days is not None else "-",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "HELD", "REFUNDED", "PER DAY", "RUNWAY DAYS"), rows))
    if not rows:
        lines.append(
            f"nothing was held or refunded between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        shortest = found[0]
        lines.append("")
        if shortest.runway_days is None:
            lines.append(f"{len(found)} customer(s) hold deposit, none of them refunding yet")
        else:
            lines.append(
                f"{len(found)} customer(s), {shortest.party_code} the shortest runway at "
                f"{shortest.runway_days} day(s)"
            )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "shortest_days": found[0].runway_days if found else None,
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "held_cents", "refunded_cents", "pace_cents", "runway_days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
