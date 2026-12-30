"""How often each customer actually pays."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.settlement_cadence import settlement_cadence


@reports.command("settlement-cadence")
@click.option(
    "--minimum",
    type=int,
    default=2,
    show_default=True,
    help="How many receipts a customer needs before a rhythm can be read.",
)
@click.option("--as-of", "as_of_text", default=None, help="The day to count back from; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def settlement_cadence_report(
    context: AppContext, minimum: int, as_of_text: str | None, out_path: str | None
) -> None:
    """Each paying customer's average gap between receipts, the slowest payer first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = settlement_cadence(context.database.connection, on=on, minimum=minimum)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.receipts),
            item.last_on.isoformat(),
            f"{item.average_gap_days:.1f}",
            str(item.days_since_last(on)),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "RECEIPTS", "LAST PAID", "GAP DAYS", "SINCE"), rows))
    if not rows:
        lines.append(f"no customer has {minimum} receipt(s) on the book")
    else:
        lines.append("")
        lines.append(f"{len(found)} paying customer(s) as of {on.isoformat()}")
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "minimum": minimum,
        "count": len(found),
        "parties": [item.payload(on) for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "receipts", "last_paid", "gap_days", "days_since"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
