"""The administrative side of a party: contact details, the cap and folding duplicates.

These are the writes an operator makes after a customer is on the books: a phone number
that changed, a cap raised for a big week, a second record keyed by mistake. They sit
apart from creating and listing parties so neither module has to know the other's queries.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import audit
from tarekeep.domain.actors import clean_name
from tarekeep.domain.party_limits import record_limit
from tarekeep.domain.party_lookup import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError, RuleViolation
from tarekeep.money import require_amount_range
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


# Every column that names a party. A merge has to repoint all of them, or the two
# records stay two records in every report that reads one of these.
_PARTY_COLUMNS = (
    ("movements", "from_party_id"),
    ("movements", "to_party_id"),
    ("containers", "holder_party_id"),
    ("deposit_holdings", "party_id"),
    ("pool_balances", "party_id"),
    ("statements", "party_id"),
    ("count_sessions", "location_party_id"),
    ("reservations", "party_id"),
    ("party_rates", "party_id"),
    ("settlements", "party_id"),
    ("party_deposit_limits", "party_id"),
)


@dataclass(frozen=True)
class MergePreview:
    """What a merge would move, before any of it moves."""

    source: str
    target: str
    moves: tuple[tuple[str, int], ...]
    blocked: str | None

    def payload(self) -> dict[str, object]:
        """The preview as the JSON surface shows it."""
        return {
            "source": self.source,
            "target": self.target,
            "moves": [{"what": what, "rows": rows} for what, rows in self.moves],
            "total": sum(rows for _, rows in self.moves),
            "blocked": self.blocked,
        }


def preview_merge(
    connection: sqlite3.Connection, *, source_reference: str, target_reference: str
) -> MergePreview:
    """Count what a merge would move, and say whether it would be refused.

    A merge is not reversible from the tool, so it is worth seeing the size of it first: a
    source with four hundred movements is a different decision from one with two.
    """
    source = require_party(connection, source_reference)
    target = require_party(connection, target_reference)
    moves: list[tuple[str, int]] = []
    for table, column in _PARTY_COLUMNS:
        rows = int(
            connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE {column} = ?",
                (source.id,),
            ).fetchone()[0]
        )
        if rows:
            moves.append((f"{table}.{column}", rows))
    blocked: str | None = None
    if source.id == target.id:
        blocked = "a party cannot be merged into itself"
    elif not target.active:
        blocked = f"party {target.code} is not active"
    else:
        outstanding = int(
            connection.execute(
                "SELECT COALESCE(SUM(quantity_outstanding), 0) FROM deposit_holdings "
                "WHERE party_id = ?",
                (source.id,),
            ).fetchone()[0]
        )
        if outstanding:
            blocked = f"party {source.code} still has {outstanding} container(s) out"
    return MergePreview(source=source.code, target=target.code, moves=tuple(moves), blocked=blocked)


def merge_parties(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    source_reference: str,
    target_reference: str,
) -> Party:
    """Fold one party record into another and leave the source closed.

    Two records for one customer happen: a docket was keyed to "HSN" and the next one to
    "HASSAN". Merging moves every row that names the source onto the target and then
    deactivates the source, so its code still resolves on old paperwork.

    The merge is refused while the source still holds anything - containers, pooled stock,
    cash or a promise - because those have to be settled against the right record first,
    and a merge is not the place to guess which one that is.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    source = require_party(connection, source_reference)
    target = require_party(connection, target_reference)
    if source.id == target.id:
        raise InputError(
            "a party cannot be merged into itself",
            code="party.merge_same",
            party=source.code,
        )
    if not target.active:
        raise RuleViolation(
            f"party {target.code} is not active, so it cannot be the one that survives",
            code="party.merge_target_inactive",
            party=target.code,
        )
    outstanding = int(
        connection.execute(
            """
            SELECT COALESCE(SUM(quantity_outstanding), 0)
            FROM deposit_holdings WHERE party_id = ?
            """,
            (source.id,),
        ).fetchone()[0]
    )
    pooled = int(
        connection.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM pool_balances WHERE party_id = ?",
            (source.id,),
        ).fetchone()[0]
    )
    cash = int(
        connection.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN kind = 'collected' THEN amount_cents
                                     ELSE -amount_cents END), 0)
            FROM settlements WHERE party_id = ?
            """,
            (source.id,),
        ).fetchone()[0]
    )
    promised = int(
        connection.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM reservations "
            "WHERE party_id = ? AND status = 'open'",
            (source.id,),
        ).fetchone()[0]
    )
    if outstanding or pooled or cash or promised:
        raise RuleViolation(
            f"party {source.code} still has {outstanding} container(s) out, {pooled} pooled, "
            f"{promised} promised and {cash} cents of cash",
            code="party.merge_has_balance",
            party=source.code,
            containers=outstanding,
            pooled=pooled,
            promised=promised,
            cash_cents=cash,
        )
    overlap = connection.execute(
        """
        SELECT 1 FROM party_rates AS a
        JOIN party_rates AS b
          ON b.party_id = :target
         AND b.container_type_id = a.container_type_id
         AND b.effective_from = a.effective_from
        WHERE a.party_id = :source
        LIMIT 1
        """,
        {"source": source.id, "target": target.id},
    ).fetchone()
    if overlap is not None:
        raise RuleViolation(
            f"both {source.code} and {target.code} have a price for the same type on the same "
            "day; settle the price list first",
            code="party.merge_rates_overlap",
            party=source.code,
        )
    for table, column in _PARTY_COLUMNS:
        connection.execute(
            f"UPDATE {table} SET {column} = ? WHERE {column} = ?",
            (target.id, source.id),
        )
    connection.execute("UPDATE parties SET active = 0 WHERE id = ?", (source.id,))
    merged = require_party(connection, target.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="party.merge",
        entity_type="party",
        entity_id=target.id,
        before={"source": source.payload(), "target": target.payload()},
        after=merged.payload(),
    )
    return merged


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
            WHERE holder_party_id = ? AND state NOT IN ('scrapped')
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
        if promised:
            raise RuleViolation(
                f"party {target.code} has {int(promised)} promise(s) still standing, "
                "so it cannot be switched off",
                code="party.still_promised",
                party=target.code,
                promises=int(promised),
            )
        cash = int(
            connection.execute(
                """
                SELECT COALESCE(SUM(CASE WHEN kind = 'collected' THEN amount_cents
                                         ELSE -amount_cents END), 0)
                FROM settlements WHERE party_id = ?
                """,
                (target.id,),
            ).fetchone()[0]
        )
        if cash:
            raise RuleViolation(
                f"party {target.code} still holds {cash} cents of deposit, "
                "so it cannot be switched off",
                code="party.still_holding_cash",
                party=target.code,
                cash_cents=cash,
            )
        if held or pooled or outstanding:
            raise RuleViolation(
                f"party {target.code} still holds {int(held) + int(pooled)} container(s) "
                f"and owes {int(outstanding)} back",
                code="party.still_holding",
                party=target.code,
                containers=int(held) + int(pooled),
                outstanding=int(outstanding),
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
