"""Container types and the deposit rate history behind them."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain.audit import events_for
from tarekeep.domain.container_types import (
    change_rate,
    create_type,
    find_type,
    list_types,
    rename_type,
    require_active_type,
    require_type,
    retire_type,
)
from tarekeep.domain.deposit_rates import latest_rate, rates_for, require_rate_in_force
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import Tracking
from tarekeep.spec.models import Actor, ContainerType
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
MARCH = date(2026, 3, 1)


def make_type(
    database: Database,
    clock: FixedClock,
    supervisor: Actor,
    *,
    code: str = "KEG50",
    deposit_cents: int = 3000,
    effective_from: date = JANUARY,
    tracking: Tracking = Tracking.SERIAL,
) -> ContainerType:
    with database.transaction() as connection:
        return create_type(
            connection,
            clock,
            actor=supervisor,
            code=code,
            name="Fifty litre keg",
            tracking=tracking,
            deposit_cents=deposit_cents,
            effective_from=effective_from,
        )


def test_create_type_records_the_opening_rate(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    assert keg.id == "cty-000001"
    assert keg.code == "KEG50"
    assert keg.tracking is Tracking.SERIAL
    rates = rates_for(database.connection, keg.id)
    assert len(rates) == 1
    assert rates[0].deposit_cents == 3000
    assert rates[0].effective_from == JANUARY
    assert rates[0].id == "drt-000001"


def test_duplicate_type_code_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    make_type(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(ConflictError) as caught:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="keg50",
            name="Duplicate",
            tracking=Tracking.POOLED,
            deposit_cents=100,
            effective_from=JANUARY,
        )
    assert caught.value.code == "type.duplicate_code"


def test_negative_opening_deposit_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(InputError) as caught:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Crate",
            tracking=Tracking.POOLED,
            deposit_cents=-1,
            effective_from=JANUARY,
        )
    assert caught.value.code == "input.invalid_amount"


def test_later_rate_applies_from_its_own_date(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference=keg.code,
            deposit_cents=3500,
            effective_from=MARCH,
        )
    february = require_rate_in_force(database.connection, keg.id, date(2026, 2, 15))
    march = require_rate_in_force(database.connection, keg.id, date(2026, 3, 1))
    assert february.deposit_cents == 3000
    assert march.deposit_cents == 3500
    assert [rate.deposit_cents for rate in rates_for(database.connection, keg.id)] == [3000, 3500]


def test_rate_history_is_append_only(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference=keg.code,
            deposit_cents=3500,
            effective_from=MARCH,
        )
        with pytest.raises(RuleViolation) as caught:
            change_rate(
                connection,
                clock,
                actor=supervisor,
                reference=keg.code,
                deposit_cents=4000,
                effective_from=date(2026, 2, 1),
            )
    assert caught.value.code == "rate.not_append_only"
    assert caught.value.details["latest_effective_from"] == "2026-03-01"


def test_a_second_rate_on_the_same_date_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(ConflictError) as caught:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference=keg.code,
            deposit_cents=3100,
            effective_from=JANUARY,
        )
    assert caught.value.code == "rate.duplicate_date"


def test_rate_before_the_first_one_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference=keg.code,
            deposit_cents=2500,
            effective_from=date(2025, 12, 1),
        )
    assert caught.value.code == "rate.not_append_only"


def test_operator_may_not_change_a_rate(
    database: Database, clock: FixedClock, supervisor: Actor, operator: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        change_rate(
            connection,
            clock,
            actor=operator,
            reference=keg.code,
            deposit_cents=3500,
            effective_from=MARCH,
        )
    assert caught.value.code == "actor.not_permitted"


def test_latest_rate_is_none_before_any_history(database: Database) -> None:
    assert latest_rate(database.connection, "cty-000999") is None


def test_lookup_and_require(database: Database, clock: FixedClock, supervisor: Actor) -> None:
    keg = make_type(database, clock, supervisor)
    assert find_type(database.connection, "keg50") == keg
    assert find_type(database.connection, keg.id) == keg
    assert find_type(database.connection, "nope") is None
    with pytest.raises(NotFoundError) as caught:
        require_type(database.connection, "nope")
    assert caught.value.code == "type.unknown"


def test_retired_type_cannot_be_used(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        retire_type(connection, clock, actor=supervisor, reference=keg.code, active=False)
        with pytest.raises(RuleViolation) as caught:
            require_active_type(connection, keg.code)
    assert caught.value.code == "type.inactive"


def test_rename_type_keeps_the_code(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        renamed = rename_type(
            connection, clock, actor=supervisor, reference=keg.code, name="Fifty litre steel keg"
        )
    assert renamed.code == "KEG50"
    assert renamed.name == "Fifty litre steel keg"
    events = events_for(database.connection, entity_type="container_type", entity_id=keg.id)
    assert [event.action for event in events] == ["type.create", "type.rename"]


def test_list_types_hides_retired_ones(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    make_type(
        database, clock, supervisor, code="CRATE", deposit_cents=500, tracking=Tracking.POOLED
    )
    with database.transaction() as connection:
        retire_type(connection, clock, actor=supervisor, reference=keg.code, active=False)
    assert [item.code for item in list_types(database.connection)] == ["CRATE"]
    assert [item.code for item in list_types(database.connection, include_inactive=True)] == [
        "CRATE",
        "KEG50",
    ]


def test_rate_change_is_signed_with_its_before_image(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference=keg.code,
            deposit_cents=3500,
            effective_from=MARCH,
        )
    events = events_for(database.connection, entity_type="container_type", entity_id=keg.id)
    assert [event.action for event in events] == ["type.create", "type.rate"]
    assert events[1].before is not None
    assert events[1].before["deposit_cents"] == 3000
    assert events[1].after is not None
    assert events[1].after["deposit_cents"] == 3500


def test_a_rate_change_keeps_the_reason_it_was_given(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The history is append-only, so the reason has to be written when the price moves."""
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference="KEG50",
            deposit_cents=3500,
            effective_from=date(2026, 6, 1),
            note="supplier raised the keg price",
        )

    history = rates_for(database.connection, keg.id)

    assert history[-1].note == "supplier raised the keg price"
    assert history[-1].payload()["note"] == "supplier raised the keg price"
    assert history[0].note is None


def test_a_retired_type_takes_no_new_price(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The rate history refuses a retired type, the same as every other write against one."""
    keg = make_type(database, clock, supervisor)
    with database.transaction() as connection:
        retire_type(connection, clock, actor=supervisor, reference=keg.code, active=False)
        with pytest.raises(RuleViolation) as caught:
            change_rate(
                connection,
                clock,
                actor=supervisor,
                reference=keg.code,
                deposit_cents=4500,
                effective_from=date(2026, 3, 1),
            )
    assert caught.value.code == "type.inactive"
