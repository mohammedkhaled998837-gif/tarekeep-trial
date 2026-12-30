"""Movements: the lists that read the cap overrides and the corrections back."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movement_records, movement_reversal, movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party, set_deposit_limit
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database
from tests.conftest import World

JANUARY = date(2026, 1, 1)
MARCH = date(2026, 3, 1)


@pytest.fixture
def world(database: Database, clock: FixedClock, supervisor: Actor) -> World:
    with database.transaction() as connection:
        keg = create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        crate = create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.POOLED,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        acme = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        beta = create_party(
            connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
        )
        carrier = create_party(
            connection, clock, actor=supervisor, code="HAUL", name="Haul", role=PartyRole.CARRIER
        )
        for serial in ("K-1", "K-2", "K-3"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference="KEG50",
                acquired_on=JANUARY,
            )
        # Pooled stock: the operator holds 100 crates on site.
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, NULL, 100)",
            (crate.id,),
        )
    return World(keg=keg, crate=crate, acme=acme, beta=beta, carrier=carrier)


def test_an_issue_inside_the_cap_carries_no_override(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=9000,
            effective_from=JANUARY,
        )
        movement = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )

    row = database.connection.execute(
        "SELECT over_cap_note, over_cap_by FROM movements WHERE id = ?", (movement.id,)
    ).fetchone()
    assert row["over_cap_note"] is None
    assert row["over_cap_by"] is None


def test_the_overrides_list_names_who_set_the_cap_aside(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
            over_cap="owner approved",
        )

    decisions = movements.cap_overrides(database.connection)

    assert len(decisions) == 1
    assert decisions[0].party_code == "ACME"
    assert decisions[0].note == "owner approved"
    assert decisions[0].signed_by == "Nadia Fouad"


def test_the_overrides_list_can_be_narrowed_to_a_period(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=3000,
            effective_from=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1", "K-2"),
            over_cap="owner approved",
        )

    assert movements.cap_overrides(database.connection, period_end=date(2025, 12, 31)) == []
    assert len(movements.cap_overrides(database.connection, period_start=JANUARY)) == 1


def test_a_reversal_names_its_original_in_a_column(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    """A correction that names its original is a fact, not a string in a free-text field."""
    with database.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        reversal = movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=original.id,
            reason="wrong party",
        )

    row = database.connection.execute(
        "SELECT reverses_movement_id, reference FROM movements WHERE id = ?", (reversal.id,)
    ).fetchone()
    assert row["reverses_movement_id"] == original.id
    assert row["reference"] == f"reversal of {original.id}"


def test_the_reversals_list_reads_the_period_and_the_signer(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=original.id,
            reason="wrong party",
            on=date(2026, 2, 2),
        )

    found = movements.reversals(database.connection)

    assert len(found) == 1
    assert found[0].original_id == original.id
    assert found[0].reason == "wrong party"
    assert found[0].signed_by == "Nadia Fouad"
    assert found[0].occurred_on == date(2026, 2, 2)
    assert movements.reversals(database.connection, period_end=JANUARY) == []


def test_the_journal_can_show_only_the_corrections(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    """A supervisor reviewing a shift wants the corrections on their own, not mixed in."""
    with database.transaction() as connection:
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
        )
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=original.id, reason="wrong party"
        )

    corrections = movement_records.recent(database.connection, corrections=True)
    clean = movement_records.recent(database.connection, corrections=False)

    assert len(corrections) == 1
    assert corrections[0].id != original.id
    assert all(movement.id != corrections[0].id for movement in clean)
    assert len(clean) >= 1


def test_the_override_list_can_be_narrowed_to_one_party(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=1000,
            effective_from=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
            over_cap="owner approved",
        )

    mine = movements.cap_overrides(database.connection, party_id=world.acme.id)
    other = movements.cap_overrides(database.connection, party_id=world.beta.id)

    assert len(mine) == 1
    assert other == []


def test_the_journal_narrows_to_the_issues_let_past_a_cap(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=1000,
            effective_from=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-1",),
            over_cap="owner approved",
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=JANUARY,
            serials=("K-2",),
            over_cap="owner approved again",
        )

    over = movement_records.recent(database.connection, over_cap=True)
    plain = movement_records.recent(database.connection, over_cap=False)

    assert len(over) == 2
    assert all(movement.id != other.id for movement in over for other in plain)


def test_the_cap_overrides_can_be_read_by_the_size_of_the_decision(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A manager reviewing the risks wants the big ones, not every crate."""
    with depot.transaction() as connection:
        connection.execute("UPDATE parties SET deposit_limit_cents = 0 WHERE code = 'ACME'")
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            quantity=4,
            over_cap="the pallet was already loaded",
        )
    with depot.transaction() as connection:
        big = movements.cap_overrides(connection, min_quantity=5)
        all_of_them = movements.cap_overrides(connection)
    assert big == []
    assert [decision.quantity for decision in all_of_them] == [4]


def test_the_override_list_can_be_narrowed_to_one_type(
    database: Database, clock: FixedClock, supervisor: Actor, world: World
) -> None:
    """A cap that was set aside for crates is not a story about kegs."""
    with database.transaction() as connection:
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=0,
            effective_from=JANUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=JANUARY,
            quantity=4,
            over_cap="the pallet was already loaded",
        )
    with database.transaction() as connection:
        kegs = movements.cap_overrides(connection, type_id=world.keg.id)
        crates = movements.cap_overrides(connection, type_id=world.crate.id)
    assert kegs == []
    assert [decision.quantity for decision in crates] == [4]
