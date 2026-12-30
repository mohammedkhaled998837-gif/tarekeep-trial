"""Party registration, lookup and lifecycle."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import audit, movements
from tarekeep.domain.audit import events_for
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import (
    clean_code,
    create_party,
    find_party,
    list_parties,
    rename_party,
    require_active_party,
    require_party,
    set_active,
    set_contact,
    set_deposit_limit,
)
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

AT = "2026-12-27T09:00:00+00:00"


def test_create_party_uppercases_the_code(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        party = create_party(
            connection,
            clock,
            actor=supervisor,
            code="acme-north",
            name="Acme North Depot",
            role=PartyRole.CUSTOMER,
        )
    assert party.id == "pty-000001"
    assert party.code == "ACME-NORTH"
    assert party.role is PartyRole.CUSTOMER


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("acme", "ACME"), ("  ab-12  ", "AB-12"), ("a1", "A1")],
)
def test_clean_code_accepts_readable_codes(raw: str, expected: str) -> None:
    assert clean_code(raw) == expected


@pytest.mark.parametrize("raw", ["", "1ACME", "A", "A B", "ACME_1", "ACME.1", "A" * 17])
def test_clean_code_refuses_anything_else(raw: str) -> None:
    with pytest.raises(InputError) as caught:
        clean_code(raw)
    assert caught.value.code == "input.invalid_code"


def test_duplicate_code_is_refused_even_after_deactivation(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        party = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        set_active(connection, clock, actor=supervisor, reference=party.code, active=False)
        with pytest.raises(ConflictError) as caught:
            create_party(
                connection,
                clock,
                actor=supervisor,
                code="ACME",
                name="Acme Again",
                role=PartyRole.CUSTOMER,
            )
    assert caught.value.code == "party.duplicate_code"


def test_operator_may_not_register_parties(
    database: Database, clock: FixedClock, operator: Actor
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        create_party(
            connection, clock, actor=operator, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
    assert caught.value.code == "actor.not_permitted"


def test_lookup_by_code_is_case_insensitive(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        party = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
    assert find_party(database.connection, "acme") == party
    assert find_party(database.connection, party.id) == party
    assert find_party(database.connection, "other") is None


def test_require_party_names_the_missing_reference(database: Database) -> None:
    with pytest.raises(NotFoundError) as caught:
        require_party(database.connection, "NOPE")
    assert caught.value.code == "party.unknown"


def test_inactive_party_cannot_be_used_for_new_business(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        party = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        set_active(connection, clock, actor=supervisor, reference="ACME", active=False)
        with pytest.raises(RuleViolation) as caught:
            require_active_party(connection, party.code)
    assert caught.value.code == "party.inactive"


def test_list_parties_filters_by_role_and_status(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="BULK",
            name="Bulk Haul",
            role=PartyRole.CARRIER,
        )
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="DEPOT1",
            name="Depot One",
            role=PartyRole.DEPOT,
        )
        set_active(connection, clock, actor=supervisor, reference="BULK", active=False)
    assert [party.code for party in list_parties(database.connection)] == ["ACME", "DEPOT1"]
    assert [party.code for party in list_parties(database.connection, role=PartyRole.DEPOT)] == [
        "DEPOT1"
    ]
    assert [party.code for party in list_parties(database.connection, include_inactive=True)] == [
        "ACME",
        "BULK",
        "DEPOT1",
    ]


def test_rename_party_keeps_the_code_and_is_signed(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        renamed = rename_party(
            connection, clock, actor=supervisor, reference="ACME", name="Acme North Depot"
        )
    assert renamed.code == "ACME"
    assert renamed.name == "Acme North Depot"
    events = events_for(database.connection, entity_type="party", entity_id=renamed.id)
    assert [event.action for event in events] == ["party.create", "party.rename"]


def test_a_deposit_limit_is_stored_and_cleared(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        capped = set_deposit_limit(
            connection, clock, actor=supervisor, reference="ACME", limit_cents=50_000
        )
        assert capped.deposit_limit_cents == 50_000
        assert require_party(connection, "ACME").deposit_limit_cents == 50_000
        lifted = set_deposit_limit(
            connection, clock, actor=supervisor, reference="ACME", limit_cents=None
        )
    assert lifted.deposit_limit_cents is None


def test_a_negative_deposit_limit_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        with pytest.raises(InputError) as caught:
            set_deposit_limit(connection, clock, actor=supervisor, reference="ACME", limit_cents=-1)
    assert caught.value.code == "input.invalid_amount"


def test_a_party_shows_what_it_holds_and_what_it_may_hold(
    database: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    """One record answers the counter question: how much, and how much room left."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=date(2026, 1, 1),
        )
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=5000,
        )
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-1",
            type_reference="KEG50",
            acquired_on=date(2026, 1, 1),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1",),
        )
    capsys.readouterr()
    assert entrypoint(["--db", str(database.path), "--at", AT, "parties", "show", "ACME"]) == 0
    output = capsys.readouterr().out
    assert "holding    1 container(s) in 1 lot(s)" in output
    assert "deposit    30.00" in output
    assert "cap        50.00" in output
    assert "headroom   20.00" in output


def test_a_party_is_registered_with_the_number_the_depot_rings(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        party = create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
            phone="+20 100 000 0000",
            email="accounts@acme.example",
        )
    assert party.phone == "+20 100 000 0000"
    assert party.email == "accounts@acme.example"


def test_a_contact_detail_can_be_changed_and_cleared(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        changed = set_contact(
            connection, clock, actor=supervisor, reference="ACME", phone="+20 100 000 0000"
        )
        assert changed.phone == "+20 100 000 0000"
        assert changed.email is None
        cleared = set_contact(connection, clock, actor=supervisor, reference="ACME", phone="")
    assert cleared.phone is None


def test_a_contact_detail_too_long_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        with pytest.raises(InputError) as raised:
            set_contact(connection, clock, actor=supervisor, reference="ACME", phone="9" * 200)
    assert raised.value.code == "input.text_too_long"


def test_renaming_a_party_keeps_the_contact_details(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A rename is a rename: the number the depot rings must survive it."""
    with database.transaction() as connection:
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
            phone="+20 100 000 0000",
            email="accounts@acme.example",
        )
        renamed = rename_party(
            connection, clock, actor=supervisor, reference="ACME", name="Acme Bakeries"
        )
        after = audit.events_for(connection, entity_type="party", entity_id=renamed.id)
    assert renamed.name == "Acme Bakeries"
    assert renamed.phone == "+20 100 000 0000"
    assert renamed.email == "accounts@acme.example"
    recorded = after[-1].after or {}
    assert recorded["phone"] == "+20 100 000 0000"


def test_deactivating_a_party_keeps_the_contact_details(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with database.transaction() as connection:
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
            phone="+20 100 000 0000",
        )
        closed = set_active(connection, clock, actor=supervisor, reference="ACME", active=False)
    assert closed.active is False
    assert closed.phone == "+20 100 000 0000"
