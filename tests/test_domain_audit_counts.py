"""A posted count and the ledger behind it are the same story.

Posting writes one movement per difference and then stamps the session. The stamp
is the operator's proof that the variance reached the book, so a session that
claims it and has no movement behind one of its lines is a difference everybody
believes is charged and nobody will look at again.
"""

from __future__ import annotations

from datetime import date

from tarekeep.clock import FixedClock
from tarekeep.domain.actors import create_actor
from tarekeep.domain.audit_invariants import counts_match_their_postings
from tarekeep.domain.count_posting import post
from tarekeep.domain.counts import close_session, open_session, record
from tarekeep.spec.enums import ActorRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database

MARCH = date(2026, 3, 1)


def _second_supervisor(database: Database, clock: FixedClock, first: Actor) -> Actor:
    """Someone other than the counter, with the right to post a count."""
    with database.transaction() as connection:
        return create_actor(
            connection, clock, name="Nadia Fahmy", role=ActorRole.SUPERVISOR, created_by=first
        )


def test_a_posted_count_with_its_movements_passes(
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
            connection,
            actor=supervisor,
            session_id=session.id,
            type_reference="CRATE",
            counted=97,
        )
        close_session(connection, clock, actor=supervisor, session_id=session.id)
        post(
            connection,
            clock,
            actor=_second_supervisor(ledger, clock, supervisor),
            session_id=session.id,
            on=MARCH,
        )
    with ledger.transaction() as connection:
        check = counts_match_their_postings(connection)
    assert check.passed, check.failures


def test_a_stamped_count_with_no_movement_behind_a_line_fails(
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
            connection,
            actor=supervisor,
            session_id=session.id,
            type_reference="CRATE",
            counted=97,
        )
        close_session(connection, clock, actor=supervisor, session_id=session.id)
        post(
            connection,
            clock,
            actor=_second_supervisor(ledger, clock, supervisor),
            session_id=session.id,
            on=MARCH,
        )
        connection.execute(
            "UPDATE movements SET reference = 'wrong docket' WHERE reference LIKE 'count %'"
        )
    with ledger.transaction() as connection:
        check = counts_match_their_postings(connection)
    assert not check.passed
    assert any(session.id in failure for failure in check.failures)
