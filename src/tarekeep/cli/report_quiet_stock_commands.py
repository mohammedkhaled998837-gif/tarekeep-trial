"""The stock nobody has touched in a while."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.quiet_stock import NEVER_MOVED, quiet_types
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("quiet-stock")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=90,
    show_default=True,
    help="Days without a movement before a type counts as quiet.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def quiet_stock(context: AppContext, over_days: int, out_path: str | None) -> None:
    """Container types nothing has moved in a long time, with what is standing."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    connection = context.database.connection
    found = quiet_types(connection, today=context.clock.now().date(), min_days=over_days)
    rows = [
        (
            item.type_code,
            item.type_name,
            "-" if item.last_moved is None else item.last_moved.isoformat(),
            str(item.days_quiet) if item.days_quiet < NEVER_MOVED else "never",
            str(item.on_hand),
            str(item.out_with_parties),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("TYPE", "NAME", "LAST MOVED", "QUIET", "ON HAND", "OUT", "VALUE"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} quiet type(s), {sum(item.on_hand for item in found)} container(s) "
        f"standing worth {format_cents(sum(item.value_cents for item in found))}"
        if found
        else f"every type has moved in the last {over_days} days"
    )
    payload: dict[str, object] = {
        "types": [item.payload() for item in found],
        "count": len(found),
        "on_hand": sum(item.on_hand for item in found),
        "value_cents": sum(item.value_cents for item in found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("type", "name", "last_moved", "quiet", "on_hand", "out", "value"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
