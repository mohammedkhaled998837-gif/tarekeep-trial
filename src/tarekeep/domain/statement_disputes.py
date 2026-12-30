"""A customer says a statement is wrong, and what the operator decided.

A statement is the operator's own account of what a party held and what it was
worth, and it goes out of the building. When the customer disagrees, the dispute
is the record of that: who raised it, when, what they said, and what was decided.
It never edits the statement. If the customer is right, the statement is replaced
by a corrected one through the ordinary supersede path, and the dispute says who
agreed and why.

One dispute stands per statement at a time. A second claim about the same
statement while one is open is a conversation that already exists, not a new one.
"""

from __future__ import annotations

import sqlite3

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.statement_dispute_queries import (
    OPEN,
    REJECTED,
    UPHELD,
    _statement_row,
    disputes,
    find_dispute,
    needing_correction,
    open_count,
    party_of,
    reason_for_correction,
    require_dispute,
)
from tarekeep.domain.statements import ISSUED, SUPERSEDED
from tarekeep.errors import InputError, RuleViolation
from tarekeep.identifiers import DISPUTE
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor, StatementDispute
from tarekeep.store.sequences import next_identifier

# The reads and the three state names live in the queries module and are re-exported
# here: this is the door the commands have always come through, and a caller asking
# this module for the open disputes is asking a question the record answers.
MAX_REASON = 500

__all__ = [
    "MAX_REASON",
    "OPEN",
    "REJECTED",
    "UPHELD",
    "disputes",
    "find_dispute",
    "mark_corrected",
    "needing_correction",
    "open_count",
    "party_of",
    "raise_dispute",
    "reason_for_correction",
    "require_dispute",
    "require_upholdable",
    "resolve_dispute",
]


def _clean(text: str, *, field: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise InputError(f"a dispute needs a {field}", code="input.missing_reason", field=field)
    if len(cleaned) > MAX_REASON:
        raise InputError(
            f"a {field} may be at most {MAX_REASON} characters",
            code="input.note_too_long",
            field=field,
            length=len(cleaned),
        )
    return cleaned


def raise_dispute(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    statement_reference: str,
    reason: str,
) -> StatementDispute:
    """Record that a customer says this statement is wrong."""
    require_capability(actor, Capability.GENERATE_STATEMENT)
    statement = _statement_row(connection, statement_reference)
    if str(statement["status"]) == SUPERSEDED:
        raise RuleViolation(
            "that statement has already been replaced; dispute the current one",
            code="dispute.statement_replaced",
            statement_id=str(statement["id"]),
        )
    if str(statement["status"]) != ISSUED:
        raise RuleViolation(
            f"a statement that is {statement['status']} cannot be disputed",
            code="dispute.statement_not_issued",
            statement_id=str(statement["id"]),
            status=str(statement["status"]),
        )
    cleaned = _clean(reason, field="reason")
    dispute_id = next_identifier(connection, DISPUTE)
    try:
        connection.execute(
            """
            INSERT INTO statement_disputes
                (id, statement_id, raised_on, raised_by, reason, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                dispute_id,
                str(statement["id"]),
                to_iso_date(clock.now().date()),
                actor.id,
                cleaned,
                OPEN,
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise RuleViolation(
            "that statement already has an open dispute",
            code="dispute.already_open",
            statement_id=str(statement["id"]),
        ) from exc
    raised = StatementDispute(
        id=dispute_id,
        statement_id=str(statement["id"]),
        raised_on=clock.now().date(),
        raised_by=actor.id,
        reason=cleaned,
        status=OPEN,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.dispute",
        entity_type="statement",
        entity_id=str(statement["id"]),
        after=raised.payload(),
    )
    return raised


def resolve_dispute(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    upheld: bool,
    note: str,
) -> StatementDispute:
    """Decide a dispute: the customer was right, or the statement stands.

    Upholding a dispute does not rewrite the statement here. The corrected
    statement is produced through the ordinary supersede path, which keeps the
    audit trail of the figures in one place; this records the decision that asked
    for it.
    """
    require_capability(actor, Capability.GENERATE_STATEMENT)
    dispute = require_dispute(connection, reference)
    if dispute.status != OPEN:
        raise RuleViolation(
            f"dispute {dispute.id} is already {dispute.status}",
            code="dispute.already_resolved",
            dispute_id=dispute.id,
            status=dispute.status,
        )
    cleaned = _clean(note, field="resolution note")
    status = UPHELD if upheld else REJECTED
    resolved_at = clock.now()
    connection.execute(
        """
        UPDATE statement_disputes
        SET status = ?, resolved_at = ?, resolved_by = ?, resolution_note = ?
        WHERE id = ?
        """,
        (status, to_timestamp(resolved_at), actor.id, cleaned, dispute.id),
    )
    resolved = StatementDispute(
        id=dispute.id,
        statement_id=dispute.statement_id,
        raised_on=dispute.raised_on,
        raised_by=dispute.raised_by,
        reason=dispute.reason,
        status=status,
        resolved_at=resolved_at,
        resolved_by=actor.id,
        resolution_note=cleaned,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.dispute_resolve",
        entity_type="statement",
        entity_id=dispute.statement_id,
        before=dispute.payload(),
        after=resolved.payload(),
    )
    return resolved


def require_upholdable(
    connection: sqlite3.Connection, *, dispute_reference: str, statement_id: str
) -> StatementDispute:
    """The dispute a correction answers, refused when it cannot answer it."""
    dispute = require_dispute(connection, dispute_reference)
    if dispute.statement_id != statement_id:
        raise RuleViolation(
            f"dispute {dispute.id} is about {dispute.statement_id}, not {statement_id}",
            code="dispute.other_statement",
            dispute_id=dispute.id,
            statement_id=dispute.statement_id,
        )
    if dispute.status != UPHELD:
        raise RuleViolation(
            f"dispute {dispute.id} is {dispute.status}, so it does not ask for a correction",
            code="dispute.not_upheld",
            dispute_id=dispute.id,
            status=dispute.status,
        )
    if dispute.corrected_by is not None:
        raise RuleViolation(
            f"dispute {dispute.id} was already corrected by {dispute.corrected_by}",
            code="dispute.already_corrected",
            dispute_id=dispute.id,
            corrected_by=dispute.corrected_by,
        )
    return dispute


def mark_corrected(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    dispute: StatementDispute,
    statement_id: str,
) -> StatementDispute:
    """Record which statement answered the claim."""
    connection.execute(
        "UPDATE statement_disputes SET corrected_by = ? WHERE id = ?",
        (statement_id, dispute.id),
    )
    corrected = StatementDispute(
        id=dispute.id,
        statement_id=dispute.statement_id,
        raised_on=dispute.raised_on,
        raised_by=dispute.raised_by,
        reason=dispute.reason,
        status=dispute.status,
        resolved_at=dispute.resolved_at,
        resolved_by=dispute.resolved_by,
        resolution_note=dispute.resolution_note,
        corrected_by=statement_id,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="statement.dispute_corrected",
        entity_type="statement",
        entity_id=dispute.statement_id,
        before=dispute.payload(),
        after=corrected.payload(),
    )
    return corrected
