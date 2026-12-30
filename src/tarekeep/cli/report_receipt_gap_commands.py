"""Deposit money written down without a receipt number."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.receipt_gaps import receipt_gaps
from tarekeep.money import format_cents, parse_cents


@reports.command("receipt-gaps")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option(
    "--min",
    "min_text",
    default="0.00",
    show_default=True,
    help="Only the settlements of at least this much.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def receipt_gap_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    min_text: str,
    out_path: str | None,
) -> None:
    """Deposit money written down in the period with no receipt to check it against."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    floor = parse_cents(min_text, field="min")
    reading = receipt_gaps(context.database.connection, since=since, until=until)
    kept = tuple(gap for gap in reading.gaps if gap.amount_cents >= floor)
    rows = [
        (
            gap.party_code,
            gap.party_name,
            gap.kind,
            format_cents(gap.amount_cents),
            gap.occurred_on.isoformat(),
            str(gap.age_days(until)),
            gap.note or "-",
        )
        for gap in kept
    ]
    lines = list(table(("PARTY", "NAME", "KIND", "AMOUNT", "DAY", "DAYS", "NOTE"), rows))
    if not rows:
        lines.append(
            f"every one of the {reading.total_count} settlement(s) between "
            f"{since.isoformat()} and {until.isoformat()} carries a receipt"
        )
    else:
        lines.append("")
        lines.append(
            f"{len(kept)} of {reading.total_count} settlement(s) unreferenced, "
            f"{format_cents(sum(gap.amount_cents for gap in kept))} of "
            f"{format_cents(reading.total_cents)}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "settlements": reading.total_count,
        "settled_cents": reading.total_cents,
        "gap_count": len(kept),
        "gap_cents": sum(gap.amount_cents for gap in kept),
        "gaps": [gap.payload(until) for gap in kept],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "kind", "amount", "day", "days", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
