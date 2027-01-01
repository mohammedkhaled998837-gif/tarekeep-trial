"""The stock nobody has touched in a while."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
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
@csv_option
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
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("TYPE", "NAME", "LAST MOVED", "QUIET", "ON HAND", "OUT", "VALUE"),
        csv_headers=("type", "name", "last_moved", "quiet", "on_hand", "out", "value"),
        closing=(
            f"{len(found)} quiet type(s), {sum(item.on_hand for item in found)} container(s) "
            f"standing worth {format_cents(sum(item.value_cents for item in found))}"
            if found
            else f"every type has moved in the last {over_days} days",
        ),
        payload={
            "types": [item.payload() for item in found],
            "count": len(found),
            "on_hand": sum(item.on_hand for item in found),
            "value_cents": sum(item.value_cents for item in found),
        },
    )
