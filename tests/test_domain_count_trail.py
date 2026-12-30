"""A count leaves a signed trail: opened, closed, posted.

The count is the control an auditor asks about, because it is the one place the yard
says what is on the shelf rather than what the ledger believes. The session carries who
opened and who posted it, but the signed record is where the story of one count is read
back, so each step is written there as it happens.
"""

from __future__ import annotations

from datetime import date

from tarekeep.clock import FixedClock
from tarekeep.domain import audit
from tarekeep.domain.actors import create_actor
from tarekeep.domain.count_posting import post
from tarekeep.domain.counts import close_session, open_session, record
from tarekeep.spec.enums import ActorRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database

MARCH = date(2026, 3, 1)


def _second_supervisor(database: Database, clock: FixedClock, first: Actor) -> Actor:
    with database.transaction() as connection:
        return create_actor(
            connection, clock, name="Nadia Fahmy", role=ActorRole.SUPERVISOR, created_by=first
        )


def test_the_three_steps_of_a_count_are_on_the_record(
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
            connection, actor=supervisor, session_id=session.id, type_reference="CRATE", counted=97
        )
        close_session(connection, clock, actor=supervisor, session_id=session.id)
    with ledger.transaction() as connection:
        post(
            connection,
            clock,
            actor=_second_supervisor(ledger, clock, supervisor),
            session_id=session.id,
            on=MARCH,
        )
    with ledger.transaction() as connection:
        events = audit.events_for(connection, entity_type="count_session", entity_id=session.id)
    assert [event.action for event in events] == ["count.open", "count.close", "count.post"]
    assert all(event.actor_id for event in events)
