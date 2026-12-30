"""Who keeps losing the depot's containers."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.loss_by_party import losses_by_party


@reports.command("loss-by-party")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def loss_by_party_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers that left the pool in the period, by customer, the worst first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = losses_by_party(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.lost),
            str(item.damaged),
            str(item.scrapped),
            str(item.entries),
            str(item.total),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "LOST", "DAMAGED", "SCRAPPED", "ENTRIES", "TOTAL"), rows))
    if not rows:
        lines.append(f"nothing left the pool between {since.isoformat()} and {until.isoformat()}")
    else:
        worst = found[0]
        lines.append("")
        lines.append(
            f"{sum(item.total for item in found)} container(s) lost, {worst.party_code} the worst "
            f"with {worst.total}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "total": sum(item.total for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "lost", "damaged", "scrapped", "entries", "total"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
