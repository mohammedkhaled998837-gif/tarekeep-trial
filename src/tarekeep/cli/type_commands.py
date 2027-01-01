"""Container type commands, including the deposit price history."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import table, yes_no
from tarekeep.cli.report_output import emit_lines, finish_report
from tarekeep.domain.container_types import (
    change_rate,
    create_type,
    list_types,
    rename_type,
    require_type,
    retire_type,
    set_type_note,
)
from tarekeep.domain.deposit_rates import rates_for
from tarekeep.domain.rate_withdrawal import withdraw
from tarekeep.money import format_cents, parse_cents
from tarekeep.spec.enums import Tracking, choice_list, parse_choice
from tarekeep.spec.models import DepositRate


@click.group()
def types() -> None:
    """Kinds of container and what their deposit is worth."""


@types.command("add")
@click.argument("code")
@click.argument("name")
@click.option(
    "--tracking", default="serial", show_default=True, help=f"One of: {choice_list(Tracking)}."
)
@click.option("--deposit", "deposit_text", required=True, help="Opening deposit, e.g. 30.00.")
@click.option("--from", "from_text", default=None, help="Date the opening rate applies from.")
@click.pass_obj
def add(
    context: AppContext,
    *,
    code: str,
    name: str,
    tracking: str,
    deposit_text: str,
    from_text: str | None,
) -> None:
    """Register a container type with its opening deposit."""
    signer = context.signed_in()
    deposit_cents = parse_cents(deposit_text, field="deposit")
    effective_from = day_or_today(context, from_text, field="effective date")
    with context.database.transaction() as connection:
        container_type = create_type(
            connection,
            context.clock,
            actor=signer,
            code=code,
            name=name,
            tracking=parse_choice(Tracking, tracking, field="tracking"),
            deposit_cents=deposit_cents,
            effective_from=effective_from,
        )
    lines = (
        f"{container_type.id}  {container_type.code}  {container_type.name}"
        f"  deposit {format_cents(deposit_cents)} from {effective_from.isoformat()}",
    )
    emit_lines(context, {"type": container_type.payload()}, lines)


def _prices(context: AppContext, type_id: str) -> tuple[DepositRate | None, DepositRate | None]:
    today = context.clock.now().date()
    history = rates_for(context.database.connection, type_id)
    return (
        next((r for r in reversed(history) if r.effective_from <= today), None),
        next((r for r in history if r.effective_from > today), None),
    )


@types.command("list")
@click.option("--all", "include_inactive", is_flag=True, help="Include retired types.")
@click.pass_obj
def list_command(context: AppContext, include_inactive: bool) -> None:
    """List container types by code."""
    found = list_types(context.database.connection, include_inactive=include_inactive)
    rows = []
    details = []
    for container_type in found:
        active, coming = _prices(context, container_type.id)
        details.append(
            {
                **container_type.payload(),
                "deposit_cents": active.deposit_cents if active else None,
                "next_rate": coming.payload() if coming else None,
            }
        )
        rows.append(
            (
                container_type.code,
                container_type.name,
                container_type.tracking.value,
                format_cents(active.deposit_cents) if active else "-",
                f"{format_cents(coming.deposit_cents)} from {coming.effective_from}"
                if coming
                else "-",
                yes_no(container_type.active),
            )
        )
    emit_lines(
        context,
        payload={"types": details, "count": len(found)},
        lines=table(("CODE", "NAME", "TRACKING", "DEPOSIT", "NEXT", "ACTIVE"), rows),
    )


@types.command("show")
@click.argument("reference")
@click.pass_obj
def show(context: AppContext, reference: str) -> None:
    """Show one container type."""
    container_type = require_type(context.database.connection, reference)
    active, coming = _prices(context, container_type.id)
    lines = (
        f"id         {container_type.id}",
        f"code       {container_type.code}",
        f"name       {container_type.name}",
        f"tracking   {container_type.tracking.value}",
        f"active     {yes_no(container_type.active)}",
        f"note       {container_type.note or '-'}",
        f"deposit    {format_cents(active.deposit_cents)} from {active.effective_from}"
        if active
        else "deposit    -",
        f"next       {format_cents(coming.deposit_cents)} from {coming.effective_from}"
        if coming
        else "next       -",
    )
    emit_lines(
        context,
        {
            "type": {
                **container_type.payload(),
                "deposit_cents": active.deposit_cents if active else None,
                "next_rate": coming.payload() if coming else None,
            }
        },
        lines,
    )


@types.command("note")
@click.argument("reference")
@click.argument("note")
@click.pass_obj
def note(context: AppContext, reference: str, note: str) -> None:
    """Write the note on a type, or clear it with an empty value."""
    with context.signed_transaction() as (connection, signer):
        container_type = set_type_note(
            connection, context.clock, actor=signer, reference=reference, note=note
        )
    emit_lines(
        context,
        payload={"type": container_type.payload()},
        lines=(f"{container_type.code}  {container_type.note or '(no note)'}",),
    )


@types.command("rate")
@click.argument("reference")
@click.option("--deposit", "deposit_text", required=True, help="New deposit, e.g. 35.00.")
@click.option("--from", "from_text", default=None, help="Date the new rate applies from.")
@click.option("--note", "note", default=None, help="Why the price moved, for the history.")
@click.pass_obj
def rate(
    context: AppContext,
    reference: str,
    deposit_text: str,
    from_text: str | None,
    note: str | None,
) -> None:
    """Announce a new deposit rate from a date."""
    signer = context.signed_in()
    deposit_cents = parse_cents(deposit_text, field="deposit")
    effective_from = day_or_today(context, from_text, field="effective date")
    with context.database.transaction() as connection:
        recorded = change_rate(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            deposit_cents=deposit_cents,
            effective_from=effective_from,
            note=note,
        )
    lines = (
        f"{recorded.id}  deposit {format_cents(recorded.deposit_cents)}"
        f" from {recorded.effective_from.isoformat()}",
    )
    emit_lines(context, {"rate": recorded.payload()}, lines)


@types.command("rates")
@click.argument("reference")
@click.option("--out", "out_path", default=None, help="Write the history to this CSV file.")
@click.pass_obj
def rates(context: AppContext, reference: str, out_path: str | None) -> None:
    """Show a type's whole deposit history."""
    container_type = require_type(context.database.connection, reference)
    history = rates_for(context.database.connection, container_type.id)
    rows = [
        (
            item.effective_from.isoformat(),
            format_cents(item.deposit_cents),
            item.note or "-",
        )
        for item in history
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("EFFECTIVE FROM", "DEPOSIT", "WHY"),
        csv_headers=("effective_from", "deposit", "why"),
        payload={
            "type": container_type.payload(),
            "rates": [item.payload() for item in history],
        },
    )


@types.command("rename")
@click.argument("reference")
@click.argument("name")
@click.pass_obj
def rename(context: AppContext, reference: str, name: str) -> None:
    """Change a type's display name."""
    with context.signed_transaction() as (connection, signer):
        container_type = rename_type(
            connection, context.clock, actor=signer, reference=reference, name=name
        )
    emit_lines(
        context,
        payload={"type": container_type.payload()},
        lines=(f"{container_type.code}  {container_type.name}",),
    )


@types.command("retire")
@click.argument("reference")
@click.pass_obj
def retire(context: AppContext, reference: str) -> None:
    """Stop issuing a type that has nothing left in circulation."""
    _switch(context, reference, active=False)


@types.command("restore")
@click.argument("reference")
@click.pass_obj
def restore(context: AppContext, reference: str) -> None:
    """Put a retired type back into service."""
    _switch(context, reference, active=True)


def _switch(context: AppContext, reference: str, *, active: bool) -> None:
    with context.signed_transaction() as (connection, signer):
        container_type = retire_type(
            connection, context.clock, actor=signer, reference=reference, active=active
        )
    state = "in service" if container_type.active else "retired"
    emit_lines(context, {"type": container_type.payload()}, (f"{container_type.code}  {state}",))


@types.command("withdraw-rate")
@click.argument("type_code")
@click.option("--from", "from_text", required=True, help="First day of the future price.")
@click.option("--reason", required=True, help="Why this price is being withdrawn.")
@click.pass_obj
def withdraw_rate(context: AppContext, type_code: str, from_text: str, reason: str) -> None:
    """Withdraw a future deposit price before any lot uses it."""
    start = day_or_today(context, from_text, field="effective date")
    with context.signed_transaction() as (connection, signer):
        rate_id = withdraw(
            connection,
            context.clock,
            actor=signer,
            container_type=require_type(connection, type_code),
            start=start,
            reason=reason,
        )
    emit_lines(context, {"withdrawn_id": rate_id}, (f"Withdrew {rate_id} scheduled for {start}",))
