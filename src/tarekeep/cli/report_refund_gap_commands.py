"""How long after the crates came back the deposit went back."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.refund_gap import refund_gaps
from tarekeep.money import format_cents


@reports.command("refund-gap")
@click.option("--since", "since_text", required=True, help="First day a refund went out.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def refund_gap_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Refunds in the period against the return before them, the longest wait first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = refund_gaps(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.refunded_on.isoformat(),
            format_cents(item.amount_cents),
            "-" if item.last_return_on is None else item.last_return_on.isoformat(),
            "-" if item.days is None else str(item.days),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "REFUNDED", "AMOUNT", "LAST RETURN", "DAYS"), rows))
    if not rows:
        lines.append(f"no refund went out between {since.isoformat()} and {until.isoformat()}")
    else:
        waited = [item.days for item in found if item.days is not None]
        lines.append("")
        lines.append(
            f"{len(found)} refund(s), {format_cents(sum(i.amount_cents for i in found))}, "
            f"{max(waited) if waited else 0} day(s) the longest wait after a return"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "amount_cents": sum(item.amount_cents for item in found),
        "refunds": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "refunded_on", "amount", "last_return", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
