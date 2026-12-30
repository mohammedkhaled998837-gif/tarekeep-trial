"""The statement shapes: what a period was worth, and what was said about it.

A statement is issued, then corrected by the next one; a settlement records what was
paid against it; a dispute records the customer saying it is wrong. They move together
because they are one conversation with a customer about one period, which is why they
sit apart from the party, container and movement shapes in
:mod:`tarekeep.spec.models`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from tarekeep.clock import to_iso_date, to_timestamp
from tarekeep.money import format_cents
from tarekeep.spec.enums import MovementKind


@dataclass(frozen=True)
class StatementLine:
    """One movement as it appears on a statement."""

    movement_id: str
    occurred_on: date
    kind: MovementKind
    type_id: str
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, Any]:
        return {
            "movement_id": self.movement_id,
            "occurred_on": to_iso_date(self.occurred_on),
            "kind": self.kind.value,
            "type_id": self.type_id,
            "quantity": self.quantity,
            "value": format_cents(self.value_cents),
            "value_cents": self.value_cents,
        }


@dataclass(frozen=True)
class Statement:
    """What one party's deposit balance did over a period."""

    id: str | None
    party_id: str
    period_start: date
    period_end: date
    status: str
    opening_value_cents: int
    issued_value_cents: int
    refunded_value_cents: int
    forfeited_value_cents: int
    closing_value_cents: int
    lines: tuple[StatementLine, ...] = ()

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "party_id": self.party_id,
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "status": self.status,
            "opening_value": format_cents(self.opening_value_cents),
            "opening_value_cents": self.opening_value_cents,
            "issued_value": format_cents(self.issued_value_cents),
            "issued_value_cents": self.issued_value_cents,
            "refunded_value": format_cents(self.refunded_value_cents),
            "refunded_value_cents": self.refunded_value_cents,
            "forfeited_value": format_cents(self.forfeited_value_cents),
            "forfeited_value_cents": self.forfeited_value_cents,
            "closing_value": format_cents(self.closing_value_cents),
            "closing_value_cents": self.closing_value_cents,
            "lines": [line.payload() for line in self.lines],
        }


@dataclass(frozen=True)
class Settlement:
    """Deposit money actually collected from a party, or handed back."""

    id: str
    party_id: str
    kind: str
    amount_cents: int
    occurred_on: date
    reference: str | None = None
    note: str | None = None
    method: str | None = None
    reverses_settlement_id: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "party_id": self.party_id,
            "kind": self.kind,
            "amount": format_cents(self.amount_cents),
            "amount_cents": self.amount_cents,
            "occurred_on": to_iso_date(self.occurred_on),
            "reference": self.reference,
            "note": self.note,
            "method": self.method,
            "reverses_settlement_id": self.reverses_settlement_id,
        }


@dataclass(frozen=True)
class StatementDispute:
    """A customer's claim that an issued statement is wrong, and how it ended."""

    id: str
    statement_id: str
    raised_on: date
    raised_by: str
    reason: str
    status: str
    resolved_at: datetime | None = None
    resolved_by: str | None = None
    resolution_note: str | None = None
    corrected_by: str | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "statement_id": self.statement_id,
            "raised_on": to_iso_date(self.raised_on),
            "raised_by": self.raised_by,
            "reason": self.reason,
            "status": self.status,
            "resolved_at": None if self.resolved_at is None else to_timestamp(self.resolved_at),
            "resolved_by": self.resolved_by,
            "resolution_note": self.resolution_note,
            "corrected_by": self.corrected_by,
        }
