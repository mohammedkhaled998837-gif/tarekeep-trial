"""Statements issued that nobody can prove were handed over."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_undelivered import undelivered_statements
from tarekeep.money import format_cents


@reports.command("statement-undelivered")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_undelivered_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period with no handover recorded, the oldest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = undelivered_statements(
        context.database.connection, since=since, until=until, today=until
    )
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.issued_on.isoformat(),
            format_cents(item.closing_cents),
            str(item.waiting_days),
        )
        for item in found
    ]
    lines = list(table(("STATEMENT", "PARTY", "NAME", "ISSUED", "CLOSING", "DAYS"), rows))
    if not rows:
        lines.append(
            f"every statement issued between {since.isoformat()} and {until.isoformat()} "
            "has a handover"
        )
    else:
        oldest = found[0]
        lines.append("")
        lines.append(
            f"{len(found)} statement(s) with no handover, {oldest.party_code} waiting "
            f"{oldest.waiting_days} day(s)"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "oldest_days": found[0].waiting_days if found else 0,
        "statements": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("statement", "party", "name", "issued_on", "closing_cents", "waiting_days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
