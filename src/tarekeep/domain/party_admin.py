"""The administrative side of a party: contact details, the cap and closing an account.

These are the writes an operator makes after a customer is on the books: a phone number
that changed, a cap raised for a big week, an account nobody trades on any more. They sit
apart from creating and listing parties so neither module has to know the other's queries.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import audit
from tarekeep.domain.actors import clean_name
from tarekeep.domain.open_statements import pending_ids
from tarekeep.domain.party_limits import record_limit
from tarekeep.domain.party_lookup import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.settlement_queries import cash_held
from tarekeep.errors import InputError, RuleViolation
from tarekeep.money import format_cents, require_amount_range
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor, Party

MAX_CONTACT_LENGTH = 120

# What a phone number and an email address may look like. Neither is validated
# against the real world - a number can be dead and a mailbox closed - but a
# detail nothing could ever dial or send to is not a contact, it is a note that
# will be printed on a letter and quietly fail.
PHONE_SHAPE = re.compile(r"^[0-9+()\-.\s]+$")
EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_contact(value: str | None, *, field: str) -> str | None:
    """Trim a phone or an email, and refuse one a letter could not use."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_CONTACT_LENGTH:
        raise InputError(
            f"{field} must be at most {MAX_CONTACT_LENGTH} characters",
            code="input.text_too_long",
            field=field,
        )
    if field == "phone" and not PHONE_SHAPE.match(cleaned):
        raise InputError(
            f"{cleaned!r} is not a phone number: digits, spaces and + - ( ) . only",
            code="input.invalid_phone",
            field=field,
            value=cleaned,
        )
    if field == "email" and not EMAIL_SHAPE.match(cleaned):
        raise InputError(
            f"{cleaned!r} is not an email address: it needs one @ and a domain",
            code="input.invalid_email",
            field=field,
            value=cleaned,
        )
    return cleaned


def set_contact(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
) -> Party:
    """Record how to reach a party, or clear a detail with an empty value.

    Contact details change without the ledger caring about anything else, so this is a
    small write of its own rather than a reason to re-register the party. Passing an
    empty string clears the detail; passing nothing leaves it as it is.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_party(connection, reference)
    new_phone = target.phone if phone is None else clean_contact(phone, field="phone")
    new_email = target.email if email is None else clean_contact(email, field="email")
    new_address = target.address if address is None else clean_contact(address, field="address")
    if new_phone == target.phone and new_email == target.email and new_address == target.address:
        return target
    connection.execute(
        "UPDATE parties SET phone = ?, email = ?, address = ? WHERE id = ?",
        (new_phone, new_email, new_address, target.id),
    )
    updated = require_party(connection, target.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.contact",
        entity_type="party",
        entity_id=target.id,
        before={
            "phone": target.phone,
            "email": target.email,
            "address": target.address,
        },
        after={
            "phone": updated.phone,
            "email": updated.email,
            "address": updated.address,
        },
    )
    return updated


def clearance(connection: sqlite3.Connection, party: Party, cash: int) -> str:
    """List the actions in order. Returning every unit releases the remaining credit."""
    commands = []
    for code, quantity in connection.execute(
        """SELECT t.code, b.quantity FROM pool_balances b JOIN container_types t ON t.id=b.type_id
           WHERE b.party_id=? AND b.quantity>0 ORDER BY t.code""",
        (party.id,),
    ):
        commands.append(
            f"movements return --party {party.code} --type {code} --quantity {quantity}"
        )
    for code, serial in connection.execute(
        """SELECT t.code, c.serial FROM containers c JOIN container_types t ON t.id=c.type_id
           WHERE c.holder_party_id=? AND c.state IN ('issued','in_transit') ORDER BY c.serial""",
        (party.id,),
    ):
        commands.append(f"movements return --party {party.code} --type {code} --serial {serial}")
    if cash:
        direction = "refunded" if cash > 0 else "collected"
        commands.append(
            f"parties settle {party.code} --{direction} --amount {format_cents(abs(cash))}"
        )
    # A collection today also answers the outstanding statements.
    if cash >= 0:
        for statement in pending_ids(connection, party.id):
            commands.append(f'statements close {statement} --reason "Account cleared"')
    for row in connection.execute(
        "SELECT id FROM reservations WHERE party_id=? AND status='open'", (party.id,)
    ):
        commands.append(f"reservations cancel {row[0]}")
    if commands and not party.active:
        commands.insert(0, f"parties activate {party.code}")
    return "\n".join(commands)


def rename_party(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    name: str,
) -> Party:
    """Change the display name behind a code; the code itself never changes."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_party(connection, reference)
    cleaned = clean_name(name, field="party name")
    connection.execute("UPDATE parties SET name = ? WHERE id = ?", (cleaned, target.id))
    # Re-read the row rather than rebuilding it here: a hand-built copy silently drops
    # every column this function does not know about, and the audit record would then
    # say the contact details were cleared.
    renamed = require_party(connection, target.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.rename",
        entity_type="party",
        entity_id=target.id,
        before=target.payload(),
        after=renamed.payload(),
    )
    return renamed


def set_active(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    active: bool,
) -> Party:
    """Stop or resume trading with a party.

    A party still holding containers cannot be switched off: the pool would lose the
    only record of who is responsible for them. The same goes for a party with a promise
    standing: the promise holds capacity against stock it means to collect, and switching
    the account off leaves a pickup nobody is allowed to make. Money is the third reason:
    a closed account with cash against it is a deposit the refund lists no longer look at,
    which is the same bar the merge holds a party to.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_party(connection, reference)
    if not active:
        held = connection.execute(
            """
            SELECT count(*) FROM containers
            WHERE holder_party_id = ? AND state NOT IN ('scrapped', 'lost')
            """,
            (target.id,),
        ).fetchone()[0]
        pooled = connection.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) FROM pool_balances
            WHERE party_id = ?
            """,
            (target.id,),
        ).fetchone()[0]
        outstanding = connection.execute(
            """
            SELECT COALESCE(SUM(quantity_outstanding), 0) FROM deposit_holdings
            WHERE party_id = ?
            """,
            (target.id,),
        ).fetchone()[0]
        promised = connection.execute(
            """
            SELECT count(*) FROM reservations
            WHERE party_id = ? AND status = 'open'
            """,
            (target.id,),
        ).fetchone()[0]
        cash = cash_held(connection, party_id=target.id)
        steps = clearance(connection, target, cash)
        if promised:
            raise RuleViolation(
                f"party {target.code} has {int(promised)} promise(s) still standing, "
                f"so it cannot be switched off. Clear in order:\n{steps}",
                code="party.still_promised",
                party=target.code,
                promises=int(promised),
            )
        if cash:
            raise RuleViolation(
                f"party {target.code} still holds {format_cents(cash)} of deposit, "
                f"so it cannot be switched off. Clear in order:\n{steps}",
                code="party.still_holding_cash",
                party=target.code,
                cash_cents=cash,
            )
        if held or pooled or outstanding:
            raise RuleViolation(
                f"party {target.code} still holds {int(held) + int(pooled)} container(s) "
                f"and owes {int(outstanding)} back. Clear in order:\n{steps}",
                code="party.still_holding",
                party=target.code,
                containers=int(held) + int(pooled),
                outstanding=int(outstanding),
            )
        if steps:
            raise RuleViolation(
                f"party {target.code} has an open statement. Clear in order:\n{steps}",
                code="party.open_statement",
                party=target.code,
            )
    connection.execute(
        "UPDATE parties SET active = ? WHERE id = ?", (1 if active else 0, target.id)
    )
    updated = require_party(connection, target.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.activate" if active else "party.deactivate",
        entity_type="party",
        entity_id=target.id,
        before=target.payload(),
        after=updated.payload(),
    )
    return updated


def set_deposit_limit(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    limit_cents: int | None,
    effective_from: date | None = None,
    note: str | None = None,
) -> Party:
    """Cap how much deposit liability a party may carry, or lift the cap.

    The cap is written twice on purpose: the column on ``parties`` is what today reads,
    and the history row is what a report about a past day reads. A cap raised in
    December must not make a November issue look refused for no reason.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_party(connection, reference)
    if limit_cents is not None:
        require_amount_range(limit_cents, field="deposit limit")
    record_limit(
        connection,
        clock,
        actor=actor,
        party=target,
        limit_cents=limit_cents,
        effective_from=clock.now().date() if effective_from is None else effective_from,
        note=note,
    )
    connection.execute(
        "UPDATE parties SET deposit_limit_cents = ? WHERE id = ?",
        (limit_cents, target.id),
    )
    return Party(
        id=target.id,
        code=target.code,
        name=target.name,
        role=target.role,
        active=target.active,
        deposit_limit_cents=limit_cents,
    )
