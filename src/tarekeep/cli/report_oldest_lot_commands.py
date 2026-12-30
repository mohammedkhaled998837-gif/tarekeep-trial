"""The deposit lots that have been out with customers the longest."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.oldest_lots import oldest_lots
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents


@reports.command("oldest-lots")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the lots that have been out at least this many days.",
)
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--as-of", "as_of_text", default=None, help="The day to age against; today.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def oldest_lots_report(
    context: AppContext,
    over_days: int | None,
    party_reference: str | None,
    as_of_text: str | None,
    out_path: str | None,
) -> None:
    """Open deposit lots, the one out longest first, with what it is still worth."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    lots = oldest_lots(connection, on=on, over_days=over_days)
    if party_reference is not None:
        only = require_party(connection, party_reference)
        lots = tuple(lot for lot in lots if lot.party_code == only.code)
    rows = [
        (
            lot.party_code,
            lot.type_code,
            lot.issued_on.isoformat(),
            str(lot.age_days(on)),
            str(lot.quantity_outstanding),
            format_cents(lot.value_cents),
        )
        for lot in lots
    ]
    lines = list(table(("PARTY", "TYPE", "ISSUED", "DAYS", "OUT", "VALUE"), rows))
    if not rows:
        lines.append(f"nothing is out on {on.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{len(lots)} lot(s), {format_cents(sum(lot.value_cents for lot in lots))} out on "
            f"{on.isoformat()}, oldest {lots[0].age_days(on)} day(s)"
        )
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(lots),
        "value_cents": sum(lot.value_cents for lot in lots),
        "lots": [lot.payload(on) for lot in lots],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "type", "issued", "days", "out", "value"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
