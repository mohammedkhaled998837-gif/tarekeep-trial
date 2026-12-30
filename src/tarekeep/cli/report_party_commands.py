"""The customer-side reports: who is still trading and who has gone quiet."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.dormancy import NEVER_SEEN, biggest_accounts, quiet_parties
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("top-parties")
@click.option("--limit", type=int, default=10, show_default=True, help="How many to list.")
@click.option(
    "--by",
    "by",
    type=click.Choice(("containers", "cash")),
    default="containers",
    show_default=True,
    help="Rank by stock out or by deposit held.",
)
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.pass_obj
def top_parties(context: AppContext, limit: int, by: str, tag: str | None) -> None:
    """The customers carrying the most stock, or the most deposit, right now."""
    if limit < 1:
        raise InputError("limit must be at least 1", code="input.limit_too_small")
    connection = context.database.connection
    found = biggest_accounts(connection, limit=limit, by=by, tag=tag)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.containers_out),
            format_cents(item.cash_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "OUT", "CASH"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} customer(s) carrying {sum(item.containers_out for item in found)} "
        f"container(s) and {format_cents(sum(item.cash_cents for item in found))} of deposit"
        if found
        else "nothing is out with anybody"
    )
    emit(
        Report(
            payload={
                "by": by,
                "parties": [item.payload() for item in found],
                "count": len(found),
            },
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reports.command("dormant")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=60,
    show_default=True,
    help="Days with nothing recorded before a customer counts as quiet.",
)
@click.option(
    "--with-stock",
    "with_stock",
    is_flag=True,
    help="Only the quiet ones still holding containers or cash.",
)
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def dormant(
    context: AppContext,
    over_days: int,
    with_stock: bool,
    tag: str | None,
    out_path: str | None,
) -> None:
    """Customers nothing has been recorded for in a long time, with what they still hold."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    connection = context.database.connection
    found = quiet_parties(
        connection,
        today=context.clock.now().date(),
        min_days=over_days,
        with_stock_only=with_stock,
        tag=tag,
    )
    rows = [
        (
            item.party_code,
            item.party_name,
            "-" if item.last_seen is None else item.last_seen.isoformat(),
            str(item.days_quiet) if item.days_quiet < NEVER_SEEN else "never",
            str(item.containers_out),
            format_cents(item.cash_cents),
            item.phone or item.email or "-",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "LAST SEEN", "DAYS QUIET", "OUT", "CASH", "REACH"), rows))
    lines.append("")
    if found:
        lines.append(
            f"{len(found)} quiet customer(s) holding "
            f"{sum(item.containers_out for item in found)} container(s) and "
            f"{format_cents(sum(item.cash_cents for item in found))} of deposit"
        )
    else:
        lines.append(f"every customer has been heard from in the last {over_days} days")
    payload: dict[str, object] = {
        "quiet": [item.payload() for item in found],
        "count": len(found),
        "containers_out": sum(item.containers_out for item in found),
        "cash_cents": sum(item.cash_cents for item in found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "last_seen", "days_quiet", "out", "cash", "reach"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
