"""Party commands."""

from __future__ import annotations

import sqlite3
import sys
from datetime import date
from typing import Any

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit, table, yes_no
from tarekeep.cli.report_output import finish_report
from tarekeep.domain import party_rates, settlements
from tarekeep.domain.container_types import require_type
from tarekeep.domain.deposit_rates import require_rate_in_force
from tarekeep.domain.holding_queries import exposure_cents, open_holdings
from tarekeep.domain.parties import (
    create_party,
    list_parties,
    merge_parties,
    rename_party,
    require_party,
    set_active,
    set_contact,
)
from tarekeep.domain.party_admin import clearance
from tarekeep.domain.party_limits import limit_history
from tarekeep.domain.party_merge import preview_merge
from tarekeep.errors import InputError
from tarekeep.money import format_cents
from tarekeep.spec.enums import PartyRole, choice_list, parse_choice


@click.group()
def parties() -> None:
    """Customers, carriers and depots the pool moves through."""


@parties.command("add")
@click.argument("code")
@click.argument("name")
@click.option(
    "--role", default="customer", show_default=True, help=f"One of: {choice_list(PartyRole)}."
)
@click.option("--phone", default=None, help="The number the depot rings about this party.")
@click.option("--email", default=None, help="Where a statement or a reminder goes.")
@click.option("--address", default=None, help="The address a delivery goes to.")
@click.pass_obj
def add(
    context: AppContext,
    code: str,
    name: str,
    role: str,
    phone: str | None,
    email: str | None,
    address: str | None,
) -> None:
    """Register a party under a code."""
    signer = context.signed_in()
    parsed_role = parse_choice(PartyRole, role, field="role")
    with context.database.transaction() as connection:
        party = create_party(
            connection,
            context.clock,
            actor=signer,
            code=code,
            name=name,
            role=parsed_role,
            phone=phone,
            email=email,
            address=address,
        )
    emit(
        Report(
            payload={"party": party.payload()},
            lines=(f"{party.id}  {party.code}  {party.name}  ({party.role.value})",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("contact")
@click.argument("reference")
@click.option("--phone", "phone", default=None, help="The number the depot rings. Empty clears it.")
@click.option("--email", "email", default=None, help="Where statements go. Empty clears it.")
@click.option("--address", "address", default=None, help="The delivery address. Empty clears it.")
@click.pass_obj
def contact(
    context: AppContext,
    reference: str,
    phone: str | None,
    email: str | None,
    address: str | None,
) -> None:
    """Record how to reach a party, or clear a detail with an empty value."""
    signer = context.signed_in()
    if phone is None and email is None and address is None:
        raise InputError(
            "pass --phone, --email or --address",
            code="input.missing_option",
        )
    with context.database.transaction() as connection:
        party = set_contact(
            connection,
            context.clock,
            actor=signer,
            reference=reference,
            phone=phone,
            email=email,
            address=address,
        )
    emit(
        Report(
            payload={"party": party.payload()},
            lines=(
                f"{party.code}  phone {party.phone or '-'}  email {party.email or '-'}"
                f"  address {party.address or '-'}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("list")
@click.option("--role", default=None, help=f"Only one role: {choice_list(PartyRole)}.")
@click.option("--all", "include_inactive", is_flag=True, help="Include parties no longer trading.")
@click.option(
    "--without-contact",
    "without_contact",
    is_flag=True,
    help="Only the parties with no phone and no email on file.",
)
@click.option("--search", "search", default=None, help="Only names or codes containing this.")
@click.option("--tag", "tag", default=None, help="Only customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the parties to this CSV file.")
@click.pass_obj
def list_command(
    context: AppContext,
    role: str | None,
    include_inactive: bool,
    without_contact: bool,
    search: str | None,
    tag: str | None,
    out_path: str | None,
) -> None:
    """List parties by code."""
    parsed_role = None if role is None else parse_choice(PartyRole, role, field="role")
    found = list_parties(
        context.database.connection,
        role=parsed_role,
        include_inactive=include_inactive,
        without_contact=without_contact,
        search=search,
        tag=tag,
    )
    rows = [
        (
            party.code,
            party.name,
            party.role.value,
            yes_no(party.active),
            party.phone or "-",
            party.email or "-",
            party.address or "-",
        )
        for party in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("CODE", "NAME", "ROLE", "ACTIVE", "PHONE", "EMAIL", "ADDRESS"),
        csv_headers=("code", "name", "role", "active", "phone", "email", "address"),
        payload={
            "parties": [party.payload() for party in found],
            "count": len(found),
        },
    )


@parties.command("show")
@click.argument("reference")
@click.pass_obj
def show(context: AppContext, reference: str) -> None:
    """Show one party by code or id, with what it holds and what it may hold."""
    connection = context.database.connection
    party = require_party(connection, reference)
    lots = open_holdings(connection, party_id=party.id)
    value = exposure_cents(connection, party_id=party.id)
    cap = party.deposit_limit_cents
    lines = [
        f"id         {party.id}",
        f"code       {party.code}",
        f"name       {party.name}",
        f"role       {party.role.value}",
        f"active     {yes_no(party.active)}",
        f"holding    {sum(lot.quantity_outstanding for lot in lots)} container(s) "
        f"in {len(lots)} lot(s)",
        f"deposit    {format_cents(value)}",
        f"cap        {format_cents(cap) if cap is not None else 'none'}",
        f"phone      {party.phone or '-'}",
        f"email      {party.email or '-'}",
        f"address    {party.address or '-'}",
    ]
    cap_since = limit_history(connection, party_id=party.id)
    if cap_since:
        last_on, last_limit, last_note = cap_since[-1]
        shown = "none" if last_limit is None else format_cents(last_limit)
        lines.append(
            f"cap from   {last_on.isoformat()}  {shown}" + (f"  ({last_note})" if last_note else "")
        )
    if cap is not None:
        lines.append(f"headroom   {format_cents(cap - value)}")
    cash = settlements.position(connection, party_id=party.id)
    lines.append(f"cash held  {format_cents(cash.held_cents)}")
    lines.append(f"forfeited  {format_cents(cash.forfeited_cents)}")
    lines.append(f"difference {format_cents(cash.difference_cents)}")
    refundable = max(0, cash.held_cents - value)
    lines.append(f"refundable {format_cents(refundable)}")
    prices = _prices(
        connection,
        party.id,
        sorted({lot.type_id for lot in lots}),
        as_of=context.clock.now().date(),
    )
    for price in prices:
        agreed = "agreed" if price["agreed"] else "list price"
        lines.append(f"price      {price['type_code']:<8} {price['deposit']:<8} ({agreed})")
    steps = clearance(connection, party, cash.held_cents).splitlines()
    if steps:
        lines.extend(["", "To close after confirming the stock and payments:", *steps])
    payload = {
        "party": party.payload(),
        "clearance": steps,
        "holding": {
            "quantity": sum(lot.quantity_outstanding for lot in lots),
            "lots": len(lots),
            "deposit_cents": value,
            "cap_cents": cap,
            "headroom_cents": None if cap is None else cap - value,
        },
        "prices": prices,
        "cash": cash.payload(),
        "refundable_cents": refundable,
        "cap_history": [
            {"from": on.isoformat(), "limit_cents": limit, "note": note}
            for on, limit, note in cap_since
        ],
    }
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _prices(
    connection: sqlite3.Connection, party_id: str, type_ids: list[str], *, as_of: date
) -> list[dict[str, Any]]:
    """What this party pays for each type it is holding: agreed price or list price."""
    prices: list[dict[str, Any]] = []
    for type_id in type_ids:
        container_type = require_type(connection, type_id)
        agreed = party_rates.rate_in_force(connection, party_id=party_id, type_id=type_id, on=as_of)
        cents = (
            agreed.deposit_cents
            if agreed is not None
            else require_rate_in_force(connection, type_id, as_of).deposit_cents
        )
        prices.append(
            {
                "type_code": container_type.code,
                "deposit": format_cents(cents),
                "deposit_cents": cents,
                "agreed": agreed is not None,
                "since": None if agreed is None else agreed.effective_from.isoformat(),
            }
        )
    return prices


@parties.command("rename")
@click.argument("reference")
@click.argument("name")
@click.pass_obj
def rename(context: AppContext, reference: str, name: str) -> None:
    """Change the name behind a code."""
    with context.signed_transaction() as (connection, signer):
        party = rename_party(
            connection, context.clock, actor=signer, reference=reference, name=name
        )
    emit(
        Report(payload={"party": party.payload()}, lines=(f"{party.code}  {party.name}",)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("merge")
@click.argument("source")
@click.argument("target")
@click.option("--confirm", is_flag=True, help="Required: the merge cannot be undone from the tool.")
@click.option("--dry-run", "dry_run", is_flag=True, help="Count what would move without moving it.")
@click.pass_obj
def merge(context: AppContext, source: str, target: str, confirm: bool, dry_run: bool) -> None:
    """Fold a duplicate party into the one that survives."""
    if dry_run:
        preview = preview_merge(
            context.database.connection,
            source_reference=source,
            target_reference=target,
        )
        rows = [(what, str(count)) for what, count in preview.moves]
        lines = list(table(("WHAT", "ROWS"), rows))
        lines.append("")
        lines.append(
            f"refused: {preview.blocked}"
            if preview.blocked
            else f"{preview.source} would move into {preview.target}"
        )
        lines.extend(preview.clearance)
        emit(
            Report(payload={"preview": preview.payload()}, lines=tuple(lines)),
            as_json=context.as_json,
            out=sys.stdout,
        )
        return
    if not confirm:
        raise InputError(
            "a merge moves every record of the source party; pass --confirm to go ahead",
            code="party.merge_unconfirmed",
        )
    signer = context.signed_in()
    with context.database.transaction() as connection:
        party = merge_parties(
            connection,
            context.clock,
            actor=signer,
            source_reference=source,
            target_reference=target,
        )
    emit(
        Report(
            payload={"party": party.payload(), "merged": source},
            lines=(f"{source} merged into {party.code}  {party.name}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("activate")
@click.argument("reference")
@click.pass_obj
def activate(context: AppContext, reference: str) -> None:
    """Resume trading with a party."""
    _switch(context, reference, active=True)


@parties.command("deactivate")
@click.argument("reference")
@click.pass_obj
def deactivate(context: AppContext, reference: str) -> None:
    """Stop trading with a party that holds nothing."""
    _switch(context, reference, active=False)


def _switch(context: AppContext, reference: str, *, active: bool) -> None:
    with context.signed_transaction() as (connection, signer):
        party = set_active(
            connection, context.clock, actor=signer, reference=reference, active=active
        )
    state = "active" if party.active else "inactive"
    emit(
        Report(payload={"party": party.payload()}, lines=(f"{party.code}  {party.name}  {state}",)),
        as_json=context.as_json,
        out=sys.stdout,
    )
