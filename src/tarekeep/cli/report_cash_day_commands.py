"""The deposit cash, read one day at a time."""

from __future__ import annotations

import sys
from datetime import timedelta

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.cash_days import cash_days
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents


@reports.command("daily-cash")
@click.option("--since", "since_text", default=None, help="First day; two weeks back by default.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--party", "party_reference", default=None, help="Only one customer's money.")
@click.option("--out", "out_path", default=None, help="Write the days to this CSV file.")
@click.pass_obj
def daily_cash(
    context: AppContext,
    since_text: str | None,
    until_text: str | None,
    party_reference: str | None,
    out_path: str | None,
) -> None:
    """Deposit money in and out each day, with the balance it left."""
    connection = context.database.connection
    until = day_or_today(context, until_text, field="until")
    since = (
        until - timedelta(days=14)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    only_party = None if party_reference is None else require_party(connection, party_reference)
    walk = cash_days(
        connection,
        since=since,
        until=until,
        party_id=None if only_party is None else only_party.id,
    )
    rows = [
        (
            day.on.isoformat(),
            format_cents(day.collected_cents),
            format_cents(day.refunded_cents),
            format_cents(day.net_cents),
            format_cents(day.balance_cents),
            str(day.receipts),
        )
        for day in walk.days
    ]
    lines = list(table(("DAY", "IN", "OUT", "NET", "BALANCE", "RECEIPTS"), rows))
    lines.append("")
    if walk.days:
        lines.append(f"opened at {format_cents(walk.opening_cents)}")
        lines.append(f"closed at {format_cents(walk.closing_cents)}")
    else:
        lines.append(
            f"no deposit money moved between {since.isoformat()} and {until.isoformat()}; "
            f"the book holds {format_cents(walk.opening_cents)}"
        )
    payload: dict[str, object] = walk.payload()
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("day", "in", "out", "net", "balance", "receipts"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
