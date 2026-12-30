"""Actor creation, lookup and lifecycle."""

from __future__ import annotations

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain.actors import (
    clean_name,
    create_actor,
    find_actor,
    list_actors,
    rename_actor,
    require_actor,
    set_active,
)
from tarekeep.domain.audit import events_for
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import ActorRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def test_first_actor_needs_no_signer(database: Database, clock: FixedClock) -> None:
    with database.transaction() as connection:
        created = create_actor(
            connection, clock, name="Nadia Fouad", role=ActorRole.SUPERVISOR, created_by=None
        )
    assert created.id == "act-000001"
    assert created.name == "Nadia Fouad"
    assert created.role is ActorRole.SUPERVISOR
    assert created.active


def test_second_actor_needs_a_signer(database: Database, clock: FixedClock) -> None:
    with database.transaction() as connection:
        create_actor(
            connection, clock, name="Nadia Fouad", role=ActorRole.SUPERVISOR, created_by=None
        )
        with pytest.raises(RuleViolation) as caught:
            create_actor(
                connection, clock, name="Hassan Adel", role=ActorRole.OPERATOR, created_by=None
            )
    assert caught.value.code == "actor.bootstrap_closed"


def test_operator_may_not_add_actors(
    database: Database, clock: FixedClock, operator: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        create_actor(
            connection, clock, name="Sami Nabil", role=ActorRole.OPERATOR, created_by=operator
        )
    assert caught.value.code == "actor.not_permitted"


def test_duplicate_actor_name_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(ConflictError) as caught:
        create_actor(
            connection,
            clock,
            name="  nadia   fouad ",
            role=ActorRole.AUDITOR,
            created_by=supervisor,
        )
    assert caught.value.code == "actor.duplicate"
    assert caught.value.details["name"] == "nadia fouad"


@pytest.mark.parametrize(("raw", "expected"), [("  Nadia  Fouad ", "Nadia Fouad"), ("A", "A")])
def test_clean_name_collapses_whitespace(raw: str, expected: str) -> None:
    assert clean_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "\t\n"])
def test_clean_name_refuses_blank(raw: str) -> None:
    with pytest.raises(InputError) as caught:
        clean_name(raw)
    assert caught.value.code == "input.blank_name"


def test_clean_name_refuses_overlong_names() -> None:
    with pytest.raises(InputError) as caught:
        clean_name("x" * 81)
    assert caught.value.code == "input.name_too_long"


def test_lookup_by_identifier_and_name(database: Database, supervisor: Actor) -> None:
    assert find_actor(database.connection, supervisor.id) == supervisor
    assert find_actor(database.connection, "nadia fouad") == supervisor
    assert find_actor(database.connection, "  NADIA FOUAD ") == supervisor
    assert find_actor(database.connection, "nobody") is None


def test_require_actor_names_the_missing_reference(database: Database) -> None:
    with pytest.raises(NotFoundError) as caught:
        require_actor(database.connection, "ghost")
    assert caught.value.code == "actor.unknown"
    assert caught.value.details["reference"] == "ghost"


def test_list_actors_hides_inactive_by_default(
    database: Database, clock: FixedClock, supervisor: Actor, operator: Actor
) -> None:
    with database.transaction() as connection:
        set_active(connection, clock, actor=supervisor, reference=operator.name, active=False)
    assert [actor.name for actor in list_actors(database.connection)] == ["Nadia Fouad"]
    assert len(list_actors(database.connection, include_inactive=True)) == 2


def test_rename_actor_keeps_the_signature_history(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        renamed = rename_actor(
            connection, clock, actor=supervisor, reference=supervisor.id, name="Nadia Fouad-Helmy"
        )
    assert renamed.id == supervisor.id
    assert renamed.name == "Nadia Fouad-Helmy"
    events = events_for(database.connection, entity_type="actor", entity_id=supervisor.id)
    assert [event.action for event in events] == ["actor.create", "actor.rename"]
    assert events[1].before is not None
    assert events[1].before["name"] == "Nadia Fouad"
    assert events[1].after is not None
    assert events[1].after["name"] == "Nadia Fouad-Helmy"


def test_rename_to_an_existing_name_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, operator: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(ConflictError) as caught:
        rename_actor(
            connection, clock, actor=supervisor, reference=operator.id, name=supervisor.name
        )
    assert caught.value.code == "actor.duplicate"


def test_actor_may_not_deactivate_itself(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        set_active(connection, clock, actor=supervisor, reference=supervisor.id, active=False)
    assert caught.value.code == "actor.self_deactivation"


def test_deactivated_actor_cannot_rename_others(
    database: Database, clock: FixedClock, supervisor: Actor, operator: Actor
) -> None:
    with database.transaction() as connection:
        set_active(connection, clock, actor=supervisor, reference=operator.id, active=False)
        retired_operator = require_actor(connection, operator.id)
        with pytest.raises(RuleViolation) as caught:
            rename_actor(
                connection,
                clock,
                actor=retired_operator,
                reference=supervisor.id,
                name="Someone Else",
            )
    assert caught.value.code == "actor.inactive"


def test_every_actor_change_is_signed(
    database: Database, clock: FixedClock, supervisor: Actor, operator: Actor
) -> None:
    with database.transaction() as connection:
        set_active(connection, clock, actor=supervisor, reference=operator.id, active=False)
    events = events_for(database.connection, entity_type="actor", entity_id=operator.id)
    assert [event.action for event in events] == ["actor.create", "actor.deactivate"]
    assert events[0].actor_id == supervisor.id
    assert events[1].actor_id == supervisor.id
