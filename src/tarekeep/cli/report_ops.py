"""Operational reports: what happened, and what wants doing about it.

These are the reports an operator reads through the day, as opposed to the
position reports that answer what the pool is worth. They share the ``reports``
group, so the command line does not change.
"""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import finish_report
from tarekeep.clock import parse_iso_date
from tarekeep.domain import (
    aged_loss,
    losses,
    quarantine,
)
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents

# Set at the bottom of the module: the fact that it imported at all is what
# registers these commands on the reports group.
registered = True


@reports.command("quarantine")
@click.option("--as-of", "as_of_text", default=None, help="Date to age against; today by default.")
@click.option(
    "--older-than",
    "older_than",
    type=int,
    default=None,
    help="Only the containers that have waited at least this many days.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def quarantine_report(
    context: AppContext,
    as_of_text: str | None,
    older_than: int | None,
    out_path: str | None,
) -> None:
    """Containers waiting for inspection, oldest first."""
    as_of = day_or_today(context, as_of_text)
    connection = context.database.connection
    found = quarantine.waiting(connection, as_of=as_of)
    if older_than is not None:
        found = [item for item in found if item.days_waiting >= older_than]
    pooled = quarantine.pooled_waiting(connection, as_of=as_of)
    payload = {
        "as_of": as_of.isoformat(),
        "pooled": [
            {"type": item.type_code, "quantity": item.quantity, "value_cents": item.value_cents}
            for item in pooled
        ],
        "waiting": [
            {
                "container_id": item.container_id,
                "serial": item.serial,
                "type": item.type_code,
                "since": item.since.isoformat(),
                "days_waiting": item.days_waiting,
                "value_cents": item.value_cents,
            }
            for item in found
        ],
        "count": len(found) + sum(item.quantity for item in pooled),
        "older_than": older_than,
    }
    rows = [
        (
            item.serial,
            item.type_code,
            item.since.isoformat(),
            str(item.days_waiting),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("SERIAL", "TYPE", "SINCE", "DAYS", "LIST VALUE"), rows))
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("serial", "type", "since", "days_waiting", "value"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    lines.append("")
    for item in pooled:
        lines.append(
            f"{item.type_code}: {item.quantity} damaged and not yet released or scrapped, "
            f"list value {format_cents(item.value_cents)}"
        )
    lines.append(
        f"{len(found) + sum(item.quantity for item in pooled)} container(s) waiting for inspection"
        if found or pooled
        else "nothing is waiting for inspection"
    )
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("losses")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", default=None, help="Last day of the period; today by default.")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option(
    "--min-quantity",
    "min_quantity",
    type=int,
    default=None,
    help="Only the losses of at least this many containers.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def losses_report(
    context: AppContext,
    from_text: str,
    to_text: str | None,
    party_reference: str | None,
    type_reference: str | None,
    min_quantity: int | None,
    out_path: str | None,
) -> None:
    """Where containers were lost, damaged, released or scrapped, and what it cost."""
    connection = context.database.connection
    found = losses.losses(
        connection,
        period_start=parse_iso_date(from_text, field="from"),
        period_end=day_or_today(context, to_text),
        party_id=None if party_reference is None else require_party(connection, party_reference).id,
        type_id=None if type_reference is None else require_type(connection, type_reference).id,
        min_quantity=min_quantity,
    )
    payload = {
        "period_start": found.period_start.isoformat(),
        "period_end": found.period_end.isoformat(),
        "quantity": found.quantity,
        "value_cents": found.value_cents,
        "rows": [
            {
                "party_code": row.party_code,
                "party_name": row.party_name,
                "type": row.type_code,
                "quantity": row.quantity,
                "lost": row.lost,
                "damaged": row.damaged,
                "scrapped": row.scrapped,
                "value_cents": row.value_cents,
                "movements": row.movements,
            }
            for row in found.rows
        ],
    }
    rows = [
        (
            row.party_code,
            row.party_name,
            row.type_code,
            str(row.quantity),
            format_cents(row.value_cents),
            str(row.movements),
            str(row.lost),
            str(row.damaged),
            str(row.scrapped),
        )
        for row in found.rows
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=(
            "PARTY",
            "NAME",
            "TYPE",
            "GONE",
            "FORFEITED",
            "MOVES",
            "LOST",
            "DAMAGED",
            "SCRAPPED",
        ),
        csv_headers=(
            "party_code",
            "party_name",
            "type",
            "quantity",
            "value",
            "movements",
            "lost",
            "damaged",
            "scrapped",
        ),
        empty="no losses",
        footer=(f"total {found.quantity} container(s), {format_cents(found.value_cents)}",),
        payload=payload,
    )


@reports.command("aged-loss")
@click.option("--as-of", "as_of_text", default=None, help="Date to age against; today by default.")
@click.option(
    "--apply", "apply_run", is_flag=True, help="Charge the write-off; default is a preview."
)
@click.pass_obj
def aged_loss_run(context: AppContext, as_of_text: str | None, apply_run: bool) -> None:
    """Preview or charge deposits older than the write-off window."""
    signer = context.signed_in()
    as_of = day_or_today(context, as_of_text)
    with context.database.transaction() as connection:
        outcome = aged_loss.run(
            connection,
            context.clock,
            actor=signer,
            as_of=as_of,
            dry_run=not apply_run,
        )
    verb = "would charge" if outcome.dry_run else "charged"
    lines = (
        f"run          {outcome.run_id or 'preview'}",
        f"as of        {outcome.as_of.isoformat()}",
        f"window       {outcome.threshold_days} days",
        f"holdings     {outcome.holdings}",
        f"quantity     {outcome.quantity}",
        f"{verb:<12} {format_cents(outcome.value_cents)}",
        *(
            f"To undo {mid} use movements reverse {mid} --on {context.clock.now().date()} "
            '--reason "write-off corrected"'
            for mid in outcome.movements
        ),
    )
    emit(
        Report(payload={"run": outcome.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )
