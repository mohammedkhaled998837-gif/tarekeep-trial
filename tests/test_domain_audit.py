"""The signed change log."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import audit
from tarekeep.domain.parties import create_party, rename_party
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_record_writes_a_signed_event(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        audit.record(
            connection,
            clock,
            actor=supervisor,
            action="party.create",
            entity_type="party",
            entity_id="pty-000001",
            after={"code": "ACME", "active": True},
        )
    events = audit.events_for(database.connection, entity_type="party", entity_id="pty-000001")
    assert len(events) == 1
    assert events[0].actor_id == supervisor.id
    assert events[0].after == {"active": True, "code": "ACME"}
    assert events[0].before is None


def test_canonical_json_sorts_keys() -> None:
    assert audit.canonical({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert audit.canonical(None) is None


def test_events_are_ordered_oldest_first(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        for index in range(3):
            audit.record(
                connection,
                clock,
                actor=supervisor,
                action=f"step.{index}",
                entity_type="party",
                entity_id="pty-000001",
            )
    events = audit.events_for(database.connection, entity_type="party", entity_id="pty-000001")
    assert [event.action for event in events] == ["step.0", "step.1", "step.2"]
    assert [event.position for event in events] == sorted(event.position for event in events)


def test_recent_returns_newest_first_with_a_limit(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        for index in range(5):
            audit.record(
                connection,
                clock,
                actor=supervisor,
                action=f"step.{index}",
                entity_type="party",
                entity_id=f"pty-00000{index}",
            )
    events = audit.recent(database.connection, limit=2)
    assert [event.action for event in events] == ["step.4", "step.3"]


@pytest.mark.parametrize(
    ("action", "entity_type"),
    [("", "party"), ("party.create", "")],
)
def test_blank_action_or_entity_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, action: str, entity_type: str
) -> None:
    with database.transaction() as connection, pytest.raises(InputError):
        audit.record(
            connection,
            clock,
            actor=supervisor,
            action=action,
            entity_type=entity_type,
            entity_id="pty-000001",
        )


def test_audit_event_rolls_back_with_its_change(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with pytest.raises(RuntimeError), database.transaction() as connection:
        audit.record(
            connection,
            clock,
            actor=supervisor,
            action="party.create",
            entity_type="party",
            entity_id="pty-000001",
        )
        raise RuntimeError("the change was abandoned")
    assert audit.events_for(database.connection, entity_type="party", entity_id="pty-000001") == []


def test_the_trail_narrows_to_one_signer(
    database: Database, clock: FixedClock, supervisor: Actor, second_supervisor: Actor
) -> None:
    """The question an auditor asks first: what did this person do, and when."""
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        create_party(
            connection,
            clock,
            actor=second_supervisor,
            code="BORE",
            name="Borealis",
            role=PartyRole.CUSTOMER,
        )

    mine = audit.trail(database.connection, actor_name="Nadia Fouad")
    parties = [event for event in mine if event.entity_type == "party"]

    assert len(parties) == 1
    assert parties[0].action == "party.create"
    assert all(event.actor_id == supervisor.id for event in mine)


def test_the_trail_narrows_to_one_kind_of_action(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        rename_party(connection, clock, actor=supervisor, reference="ACME", name="Acme North")

    renamed = audit.trail(database.connection, action_prefix="party.rename")

    assert len(renamed) == 1
    assert renamed[0].action == "party.rename"


def test_the_trail_reads_a_period_and_a_limit(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        for code in ("ACME", "BORE", "CINQ"):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=code.title(),
                role=PartyRole.CUSTOMER,
            )

    assert len(audit.trail(database.connection, limit=2)) == 2
    assert audit.trail(database.connection, since=date(2027, 1, 1)) == []
    assert len(audit.trail(database.connection, entity_type="party")) == 3


def test_the_trail_counts_the_changes_per_person(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        for code in ("ACME", "BORE"):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=code.title(),
                role=PartyRole.CUSTOMER,
            )

    counted = audit.trail_by_actor(database.connection, entity_type="party")

    assert counted == [("Nadia Fouad", 2)]
