"""Who the deposit money moved for in a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.cash_flow import cash_flow
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("cash-flow")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--limit", type=int, default=20, show_default=True, help="How many to list.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def cash_flow_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    limit: int,
    out_path: str | None,
) -> None:
    """The parties that moved the most deposit money in the period, biggest first."""
    if limit < 0:
        raise InputError("limit cannot be negative", code="input.limit_negative")
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = cash_flow(context.database.connection, since=since, until=until, limit=limit)
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.collected_cents),
            format_cents(item.refunded_cents),
            format_cents(item.net_cents),
            str(item.receipts),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "IN", "BACK", "NET", "RECEIPTS"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} customer(s) moved {format_cents(sum(i.collected_cents for i in found))} in "
        f"and {format_cents(sum(i.refunded_cents for i in found))} back"
        if found
        else f"no deposit money moved between {since.isoformat()} and {until.isoformat()}"
    )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "parties": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "in", "back", "net", "receipts"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
