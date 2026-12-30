"""The list a collector works through."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.collection_run import NEVER_PAID, collection_run
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("collection-run")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only the parties who have not paid for at least this many days.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def collection_run_report(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Parties owing deposit, biggest gap first, with when they last paid."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    found = collection_run(
        context.database.connection, today=context.clock.now().date(), over_days=over_days
    )
    rows = [
        (
            item.party_code,
            item.party_name,
            format_cents(item.owed_cents),
            format_cents(item.cash_cents),
            format_cents(item.gap_cents),
            "-" if item.last_paid is None else item.last_paid.isoformat(),
            str(item.days_since) if item.days_since < NEVER_PAID else "never",
            item.phone or item.email or "-",
        )
        for item in found
    ]
    lines = list(
        table(("PARTY", "NAME", "OWED", "PAID", "GAP", "LAST PAID", "DAYS", "REACH"), rows)
    )
    lines.append("")
    lines.append(
        f"{len(found)} customer(s) to collect from, "
        f"{format_cents(sum(item.gap_cents for item in found))} in total"
        if found
        else "nobody owes deposit today"
    )
    payload: dict[str, object] = {
        "parties": [item.payload() for item in found],
        "count": len(found),
        "gap_cents": sum(item.gap_cents for item in found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "owed", "paid", "gap", "last_paid", "days", "reach"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
