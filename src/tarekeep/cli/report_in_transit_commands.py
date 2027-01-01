"""What is on the road with a carrier right now."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.in_transit import carrier_totals, in_transit
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents


@reports.command("in-transit")
@click.option("--as-of", "as_of_text", default=None, help="Day to read; today by default.")
@click.option("--carrier", "carrier_reference", default=None, help="Only one carrier.")
@click.option("--from", "from_reference", default=None, help="Only stock that came from one party.")
@csv_option
@click.pass_obj
def in_transit_report(
    context: AppContext,
    as_of_text: str | None,
    carrier_reference: str | None,
    from_reference: str | None,
    out_path: str | None,
) -> None:
    """Serials with a carrier, the longest on the road first, with what they carry."""
    connection = context.database.connection
    as_of = day_or_today(context, as_of_text, field="as-of")
    carrier_id = (
        None if carrier_reference is None else require_party(connection, carrier_reference).id
    )
    from_id = None if from_reference is None else require_party(connection, from_reference).id
    found = in_transit(connection, as_of=as_of, carrier_id=carrier_id, from_party_id=from_id)
    rows = [
        (
            item.carrier_code,
            item.carrier_name,
            item.from_code,
            item.serial,
            item.type_code,
            item.since.isoformat(),
            str(item.days),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = []
    for code, name, count, value in carrier_totals(found):
        lines.append(f"{code} ({name}): {count} container(s), {format_cents(value)}")
    lines.append(
        f"{len(found)} container(s) on the road, "
        f"{format_cents(sum(item.value_cents for item in found))} of deposit"
    )
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("CARRIER", "NAME", "FROM", "SERIAL", "TYPE", "SINCE", "DAYS", "VALUE"),
        csv_headers=(
            "carrier",
            "name",
            "from_party",
            "serial",
            "type",
            "since",
            "days",
            "value",
        ),
        empty=f"nothing was with a carrier on {as_of.isoformat()}",
        closing=lines,
        payload={
            "as_of": as_of.isoformat(),
            "containers": len(found),
            "value_cents": sum(item.value_cents for item in found),
            "rows": [item.payload() for item in found],
        },
    )
