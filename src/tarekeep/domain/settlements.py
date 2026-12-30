"""Deposit money that actually moved: what was collected, what was handed back.

The holdings say what the operator owes back; they say nothing about the cash. A
depot takes a deposit at the counter and hands it back when the crates come home,
and the two accounts only agree when somebody writes the money down.

So a settlement is one movement of cash between a party and the operator. It is not
a payment for goods and it does not touch the containers: it is the other half of
the deposit, and the difference between what is held and what is owed is the number
a month-end reconciliation starts from.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit, periods
from tarekeep.domain.parties import require_active_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.settlement_queries import (
    CashPosition,
    cash_held,
    cash_held_as_of,
    corrections_in,
    period_corrections,
    period_totals,
    position,
    require,
    settlements,
)
from tarekeep.errors import InputError, RuleViolation
from tarekeep.identifiers import SETTLEMENT
from tarekeep.money import require_amount_range
from tarekeep.spec.enums import Capability, PartyRole
from tarekeep.spec.models import Actor, Party, Settlement
from tarekeep.store.sequences import next_identifier

__all__ = [
    "COLLECTED",
    "KINDS",
    "PAYMENT_METHODS",
    "REFUNDED",
    "CashPosition",
    "cash_held",
    "corrections_in",
    "period_corrections",
    "period_totals",
    "position",
    "record",
    "require",
    "reverse",
    "settlements",
]

COLLECTED = "collected"
PAYMENT_METHODS = ("cash", "cheque", "transfer", "mobile")
REFUNDED = "refunded"
KINDS = (COLLECTED, REFUNDED)


def _require_payable(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    party_reference: str,
    kind: str,
    amount_cents: int,
    occurred_on: date,
) -> Party:
    """Refuse a settlement the ledger cannot stand behind, and return its party.

    Every refusal here is a fact about the cash: the direction has to be one of the
    two, the amount has to be money, the day has to be an open one that has happened,
    and a refund cannot hand back more than the party paid in.
    """
    if kind not in KINDS:
        raise InputError(
            "a settlement is either collected or refunded",
            code="input.invalid_kind",
            field="kind",
            value=kind,
        )
    require_amount_range(amount_cents, field="amount")
    if amount_cents <= 0:
        raise InputError(
            "a settlement is for at least one cent",
            code="input.invalid_amount",
            field="amount",
            value=amount_cents,
        )
    party = require_active_party(connection, party_reference)
    if party.role is not PartyRole.CUSTOMER:
        raise RuleViolation(
            f"{party.code} is a {party.role.value}, so deposit money does not move for it",
            code="settlement.not_a_customer",
            party=party.code,
            role=party.role.value,
        )
    periods.require_open(connection, occurred_on)
    periods.require_not_future(
        clock, occurred_on, code="settlement.in_future", subject="settlement"
    )
    if kind == REFUNDED:
        # The cash a refund is paid out of is the cash held on the day it went back,
        # not the cash held now: a refund dated before the collection that paid for it
        # was never covered, and reading today's balance would let it through on money
        # that arrived afterwards.
        held = cash_held_as_of(connection, on=occurred_on, party_id=party.id)
        if amount_cents > held:
            raise RuleViolation(
                f"{party.code} has {held} cent(s) of deposit held, so {amount_cents} "
                "cannot be handed back",
                code="settlement.refund_exceeds_held",
                party=party.code,
                held_cents=held,
                requested_cents=amount_cents,
            )
    return party


def record(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    party_reference: str,
    kind: str,
    amount_cents: int,
    occurred_on: date,
    reference: str | None = None,
    note: str | None = None,
    method: str | None = None,
    payout_run_id: str | None = None,
) -> Settlement:
    """Write down one movement of deposit money."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    if method is not None and method not in PAYMENT_METHODS:
        raise InputError(
            f"method must be one of {', '.join(PAYMENT_METHODS)}",
            code="settlement.method_unknown",
            method=method,
        )
    party = _require_payable(
        connection,
        clock,
        party_reference=party_reference,
        kind=kind,
        amount_cents=amount_cents,
        occurred_on=occurred_on,
    )
    settlement_id = next_identifier(connection, SETTLEMENT)
    connection.execute(
        """
        INSERT INTO settlements
            (id, party_id, kind, amount_cents, occurred_on, reference, note, method,
             recorded_at, recorded_by, payout_run_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            settlement_id,
            party.id,
            kind,
            amount_cents,
            to_iso_date(occurred_on),
            reference,
            note,
            method,
            to_timestamp(clock.now()),
            actor.id,
            payout_run_id,
        ),
    )
    written = Settlement(
        id=settlement_id,
        party_id=party.id,
        kind=kind,
        amount_cents=amount_cents,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
        method=method,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action=f"settlement.{kind}",
        entity_type="party",
        entity_id=party.id,
        after=written.payload(),
    )
    return written


def _require_correctable(
    connection: sqlite3.Connection, settlement_id: str, reason: str
) -> Settlement:
    """The receipt, if it can still be corrected: not a correction, not already one."""
    if not reason.strip():
        raise InputError(
            "a reversal needs a reason",
            code="settlement.missing_reason",
            settlement=settlement_id,
        )
    original = require(connection, settlement_id)
    if original.reverses_settlement_id is not None:
        raise RuleViolation(
            f"{original.id} is itself a correction and cannot be corrected again",
            code="settlement.not_reversible",
            settlement=original.id,
        )
    already = connection.execute(
        "SELECT id FROM settlements WHERE reverses_settlement_id = ?", (original.id,)
    ).fetchone()
    if already is not None:
        raise RuleViolation(
            f"{original.id} was already corrected by {already['id']}",
            code="settlement.already_reversed",
            settlement=original.id,
            reversal=str(already["id"]),
        )
    return original


def _write_reversal(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Settlement,
    when: date,
    reason: str,
) -> Settlement:
    """The opposite settlement, signed, naming the receipt it corrects."""
    kind = REFUNDED if original.kind == COLLECTED else COLLECTED
    reversal_id = next_identifier(connection, SETTLEMENT)
    reference = f"reversal of {original.id}"
    connection.execute(
        """
        INSERT INTO settlements
            (id, party_id, kind, amount_cents, occurred_on, reference, note,
             recorded_at, recorded_by, reverses_settlement_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            reversal_id,
            original.party_id,
            kind,
            original.amount_cents,
            to_iso_date(when),
            reference,
            reason.strip(),
            to_timestamp(clock.now()),
            actor.id,
            original.id,
        ),
    )
    written = Settlement(
        id=reversal_id,
        party_id=original.party_id,
        kind=kind,
        amount_cents=original.amount_cents,
        occurred_on=when,
        reference=reference,
        note=reason.strip(),
        reverses_settlement_id=original.id,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="settlement.reversed",
        entity_type="party",
        entity_id=original.party_id,
        before=original.payload(),
        after=written.payload(),
    )
    return written


def reverse(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    settlement_id: str,
    reason: str,
    on: date | None = None,
) -> Settlement:
    """Correct a settlement that was written down wrongly, by writing its opposite.

    History is never edited: the correction is a second settlement, signed, naming the
    receipt it corrects, so the cash position nets to the right figure and both entries
    stay visible. One settlement is corrected once - a second reversal would cancel the
    first and leave the position where the mistake put it.

    The reversal is dated the day of the original by default. When that day is in a
    closed period the operator passes ``on`` and books the correction in the open month.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    original = _require_correctable(connection, settlement_id, reason)
    when = original.occurred_on if on is None else on
    periods.require_not_before(
        when,
        floor=original.occurred_on,
        code="settlement.reversal_before_original",
        subject="settlement correction",
    )
    periods.require_open(connection, when)
    periods.require_not_future(clock, when, code="settlement.in_future", subject="settlement")
    return _write_reversal(
        connection, clock, actor=actor, original=original, when=when, reason=reason
    )
