"""A count that is not on the record cannot be asked about later.

The session row remembers who opened and posted it, but the signed record is the page an
auditor reads. A count missing from it is a difference with no name against it, and the
audit reports the gap rather than the number.
"""

from __future__ import annotations

from tarekeep.clock import FixedClock
from tarekeep.domain.audit_record_invariants import counts_are_on_the_record
from tarekeep.domain.counts import close_session, open_session, record
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_a_counted_session_is_on_the_record(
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
    with ledger.transaction() as connection:
        check = counts_are_on_the_record(connection)
    assert check.passed, check.failures


def test_a_session_written_around_the_tool_is_a_finding(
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
        connection.execute(
            "DELETE FROM audit_events WHERE entity_type = 'count_session' AND entity_id = ?",
            (session.id,),
        )
    with ledger.transaction() as connection:
        check = counts_are_on_the_record(connection)
    assert not check.passed
    assert any(session.id in failure for failure in check.failures)
