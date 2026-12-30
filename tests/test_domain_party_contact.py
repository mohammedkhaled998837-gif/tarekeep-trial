"""A contact detail has to be something a letter could actually use.

A phone number of "call me maybe" or an email of "not-an-email" sits happily in a
text column, is printed on the page that goes to the customer, and fails at the
moment the depot needs it. The write is refused instead, and the detail already on
the party is left as it was.
"""

from __future__ import annotations

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain.parties import create_party, require_party, set_contact
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole
from tarekeep.spec.models import Actor
from tarekeep.store import Database


def _acme(database: Database, clock: FixedClock, supervisor: Actor) -> None:
    with database.transaction() as connection:
        create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )


def test_a_phone_with_letters_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _acme(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(InputError) as refused:
        set_contact(connection, clock, actor=supervisor, reference="ACME", phone="call me maybe")
    assert refused.value.code == "input.invalid_phone"


def test_an_email_without_a_domain_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _acme(database, clock, supervisor)
    with database.transaction() as connection, pytest.raises(InputError) as refused:
        set_contact(connection, clock, actor=supervisor, reference="ACME", email="not-an-email")
    assert refused.value.code == "input.invalid_email"


def test_a_refused_detail_leaves_the_one_on_file(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _acme(database, clock, supervisor)
    with database.transaction() as connection:
        set_contact(connection, clock, actor=supervisor, reference="ACME", phone="0100")
    with database.transaction() as connection, pytest.raises(InputError):
        set_contact(connection, clock, actor=supervisor, reference="ACME", phone="ring the yard")
    with database.transaction() as connection:
        assert require_party(connection, "ACME").phone == "0100"


def test_a_usable_phone_and_email_are_kept_as_written(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _acme(database, clock, supervisor)
    with database.transaction() as connection:
        party = set_contact(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            phone="+20 100 000 0000",
            email="yard@acme.example",
        )
    assert party.phone == "+20 100 000 0000"
    assert party.email == "yard@acme.example"


def test_an_address_is_not_held_to_a_phone_or_an_email_shape(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    _acme(database, clock, supervisor)
    with database.transaction() as connection:
        party = set_contact(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            address="Gate 4, Industrial Zone B, 6th of October",
        )
    assert party.address == "Gate 4, Industrial Zone B, 6th of October"
