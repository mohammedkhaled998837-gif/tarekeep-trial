"""Period-close commands."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.clock import parse_iso_date
from tarekeep.domain import period_review, periods
from tarekeep.money import format_cents


@click.group("periods")
def periods_group() -> None:
    """Close the months that have been reported, and reopen one when it must be."""


@periods_group.command("close")
@click.option("--from", "from_text", required=True, help="First day of the period to close.")
@click.option("--to", "to_text", required=True, help="Last day of the period to close.")
@click.option("--note", default=None, help="What was reported, for the record.")
@click.pass_obj
def close_command(context: AppContext, from_text: str, to_text: str, note: str | None) -> None:
    """Close a period so nothing more can be posted into it."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        closed = periods.close(
            connection,
            context.clock,
            actor=signer,
            period_start=parse_iso_date(from_text, field="from"),
            period_end=parse_iso_date(to_text, field="to"),
            note=note,
        )
    _show(context, closed)


@periods_group.command("reopen")
@click.argument("period_id")
@click.option("--reason", required=True, help="Why the period has to be reopened.")
@click.pass_obj
def reopen_command(context: AppContext, period_id: str, reason: str) -> None:
    """Lift a close, recording who did it and why."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        reopened = periods.reopen(
            connection,
            context.clock,
            actor=signer,
            period_reference=period_id,
            reason=reason,
        )
    _show(context, reopened)


@periods_group.command("list")
@click.option("--all", "include_open", is_flag=True, help="Include periods that were reopened.")
@click.option("--out", "out_path", default=None, help="Write the periods to this CSV file.")
@click.pass_obj
def list_command(context: AppContext, include_open: bool, out_path: str | None) -> None:
    """The closed periods, newest first."""
    found = periods.listing(context.database.connection, include_open=include_open)
    payload: dict[str, object] = {"periods": [period.payload() for period in found]}
    rows = [
        (
            period.id,
            period.period_start.isoformat(),
            period.period_end.isoformat(),
            "reopened" if period.is_open else "closed",
            period.note or "-",
        )
        for period in found
    ]
    lines = list(table(("ID", "FROM", "TO", "STATE", "NOTE"), rows))
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("id", "from", "to", "state", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@periods_group.command("review")
@click.option("--from", "from_text", required=True, help="First day of the month to review.")
@click.option("--to", "to_text", required=True, help="Last day of the month to review.")
@click.pass_obj
def review_command(context: AppContext, from_text: str, to_text: str) -> None:
    """What a month holds, and whether it is ready to close."""
    found = period_review.review(
        context.database.connection,
        period_start=parse_iso_date(from_text, field="from"),
        period_end=parse_iso_date(to_text, field="to"),
    )
    lines = [
        f"period         {found.period_start} to {found.period_end}",
        f"state          {_state(found)}",
        f"movements      {found.movements} ({found.quantity} containers)",
        f"statements     {found.statements} for {found.parties} party/parties",
        f"open counts    {found.open_counts}",
        f"aged-loss runs {found.aged_loss_runs}",
        f"late changes   {found.late_changes}",
        f"ready to close {'yes' if found.ready else 'no'}",
    ]
    if found.by_kind:
        lines.append("")
        lines.extend(
            table(
                ("KIND", "MOVEMENTS"),
                [(kind, str(total)) for kind, total in found.by_kind.items()],
            )
        )
    emit(
        Report(payload=found.payload(), lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


def _state(found: period_review.PeriodReview) -> str:
    """How the month stands, naming the close that covers it."""
    if not found.is_closed:
        return "open"
    return f"closed as {found.closed_period_id}"


@periods_group.command("changes")
@click.option("--period", "period_id", default=None, help="Only one closed period.")
@click.pass_obj
def changes_command(context: AppContext, period_id: str | None) -> None:
    """What landed in a period after its figures went out."""
    connection = context.database.connection
    if period_id is not None:
        periods.require(connection, period_id)
    found = period_review.post_close_changes(connection, period_reference=period_id)
    payload = {
        "changes": [
            {
                "period_id": change.period_id,
                "movement_id": change.movement_id,
                "occurred_on": change.occurred_on.isoformat(),
                "kind": change.kind,
                "quantity": change.quantity,
                "value_cents": change.value_cents,
                "recorded_at": change.recorded_at,
                "actor": change.actor_name,
            }
            for change in found
        ]
    }
    rows = [
        (
            change.period_id,
            change.movement_id,
            change.occurred_on.isoformat(),
            change.kind,
            str(change.quantity),
            format_cents(change.value_cents),
            change.actor_name,
        )
        for change in found
    ]
    lines = list(table(("PERIOD", "MOVEMENT", "DATED", "KIND", "QTY", "VALUE", "BY"), rows))
    lines.append("")
    lines.append(f"{len(found)} movement(s) landed after the close")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@periods_group.command("show")
@click.argument("period_id")
@click.pass_obj
def show_command(context: AppContext, period_id: str) -> None:
    """One closed period, with the reopen that lifted it when there was one."""
    _show(context, periods.require(context.database.connection, period_id))


def _show(context: AppContext, closed: periods.ClosedPeriod) -> None:
    payload = {"period": closed.payload()}
    lines = [
        f"id             {closed.id}",
        f"period         {closed.period_start} to {closed.period_end}",
        f"state          {'reopened' if closed.is_open else 'closed'}",
        f"closed         {closed.closed_at} by {closed.closed_by}",
    ]
    if closed.note:
        lines.append(f"note           {closed.note}")
    if closed.is_open:
        lines.append(f"reopened       {closed.reopened_at}")
        lines.append(f"reason         {closed.reopen_reason}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
