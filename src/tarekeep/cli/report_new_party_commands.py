"""Customers who opened an account in a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.new_parties import new_parties
from tarekeep.money import format_cents


@reports.command("new-parties")
@click.option("--since", "since_text", required=True, help="First day an account was opened.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def new_party_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Accounts opened in the period, with what they hold now, the biggest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = new_parties(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.role,
            item.opened_on.isoformat(),
            str(item.movements),
            str(item.quantity_out),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "ROLE", "OPENED", "MOVEMENTS", "OUT", "DEPOSIT"), rows))
    if not rows:
        lines.append(f"no account was opened between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} account(s) opened, {sum(i.quantity_out for i in found)} container(s) "
            f"out, {format_cents(sum(i.value_cents for i in found))} of deposit"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "value_cents": sum(item.value_cents for item in found),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "role", "opened", "movements", "quantity_out", "deposit"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
