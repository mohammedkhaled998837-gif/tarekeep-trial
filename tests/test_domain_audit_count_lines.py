"""A count that was closed counted every line in it.

Closing freezes the variances. A line nobody counted has no variance to freeze, so a closed
session with one of those says the site was counted and a type in it never was.
"""

from __future__ import annotations

from tarekeep.clock import FixedClock
from tarekeep.domain.audit_record_invariants import closed_counts_counted_every_line
from tarekeep.domain.counts import close_session, open_session, record
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_a_counted_session_passes(ledger: Database, clock: FixedClock, supervisor: Actor) -> None:
    with ledger.transaction() as connection:
        session = open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=100
        )
        close_session(connection, clock, actor=supervisor, session_id=session.id)
    with ledger.transaction() as connection:
        check = closed_counts_counted_every_line(connection)
    assert check.passed, check.failures


def test_a_closed_session_with_an_uncounted_line_is_a_finding(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with ledger.transaction() as connection:
        session = open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        record(
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=100
        )
        close_session(connection, clock, actor=supervisor, session_id=session.id)
        connection.execute(
            "UPDATE count_lines SET counted_quantity = NULL, variance_quantity = NULL "
            "WHERE session_id = ?",
            (session.id,),
        )
    with ledger.transaction() as connection:
        check = closed_counts_counted_every_line(connection)
    assert not check.passed
    assert any(session.id in failure for failure in check.failures)
