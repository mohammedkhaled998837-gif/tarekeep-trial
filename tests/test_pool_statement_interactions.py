"""The money and the lots, checked against each other.

A statement's opening balance has to ignore a transfer, a reversed return must not
count the lot twice, and the closing value has to equal what the party still holds.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import (
    audit_check,
    count_posting,
    counts,
    movement_reversal,
    movements,
    summary,
)
from tarekeep.domain.container_types import create_type, require_type
from tarekeep.domain.containers import register
from tarekeep.domain.holding_queries import exposure_cents, open_holdings
from tarekeep.domain.parties import create_party
from tarekeep.domain.pool_balances import balance_at
from tarekeep.domain.statement_ledger import opening_value
from tarekeep.errors import RuleViolation, StoreError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, ContainerType, Movement, Party
from tarekeep.store import Database
from tests.money_helpers import statement

NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)
TODAY = date(2026, 12, 27)


def _agree(
    connection: sqlite3.Connection, crate: ContainerType, parties: tuple[Party, ...], label: str
) -> None:
    """A party's pooled balance and its open lots are the same stock."""
    for party in parties:
        pooled = balance_at(connection, type_id=crate.id, party_id=party.id)
        lots = sum(lot.quantity_outstanding for lot in open_holdings(connection, party_id=party.id))
        assert pooled == lots, f"{label}: {party.code} {pooled} pooled against {lots} in lots"
    site = balance_at(connection, type_id=crate.id, party_id=None)
    assert site >= 0, f"{label}: the site holds {site}"


def _two_parties_with_stock(
    connection: sqlite3.Connection, clock: FixedClock, supervisor: Actor
) -> tuple[ContainerType, tuple[Party, ...], Movement]:
    """Ten crates on site, six issued to one customer, and that customer's return."""
    create_type(
        connection,
        clock,
        actor=supervisor,
        code="CRATE",
        name="Bakery crate",
        tracking=Tracking.POOLED,
        deposit_cents=500,
        effective_from=date(2026, 1, 1),
    )
    crate = require_type(connection, "CRATE")
    acme = create_party(
        connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
    )
    beta = create_party(
        connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
    )
    movements.intake(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        occurred_on=date(2026, 1, 2),
        quantity=10,
    )
    movements.issue(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        party_reference="ACME",
        occurred_on=date(2026, 1, 3),
        quantity=6,
    )
    returned = movements.give_back(
        connection,
        clock,
        actor=supervisor,
        type_reference="CRATE",
        party_reference="ACME",
        occurred_on=date(2026, 1, 4),
        quantity=1,
    )
    return crate, (acme, beta), returned


def test_reversing_a_later_issue_closes_its_own_lot(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """An earlier lot still open must not be closed in place of the issue being undone."""
    with depot.transaction() as connection:
        first = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=4,
        )
        second = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 6),
            quantity=6,
        )

    with depot.transaction() as connection:
        movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=second.id,
            reason="wrong party",
            on=date(2026, 11, 7),
        )

    lots = depot.connection.execute(
        "SELECT issue_movement_id, quantity_outstanding FROM deposit_holdings ORDER BY issued_on"
    ).fetchall()
    assert [(row["issue_movement_id"], row["quantity_outstanding"]) for row in lots] == [
        (first.id, 4),
        (second.id, 0),
    ]
    assert exposure_cents(depot.connection) == 2000


def test_a_statement_with_a_transfer_and_a_damage_audits_clean(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The audit must classify lines the way the statement was built, not its own way."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=8,
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            from_reference="ACME",
            to_reference="BORE",
            occurred_on=date(2026, 11, 10),
            quantity=3,
        )
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 15),
            quantity=1,
        )
    statement(depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30))
    statement(depot, clock, supervisor, party="BORE", start=NOVEMBER, end=date(2026, 11, 30))

    report = audit_check.verify(depot.connection)

    assert report.ok, report.payload()


def test_an_ordinary_count_leaves_the_ledger_healthy(
    depot: Database, clock: FixedClock, supervisor: Actor, second_supervisor: Actor
) -> None:
    """A posted count must not leave a variance the audit calls an inconsistency."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=6,
        )
        session = counts.open_session(
            connection,
            clock,
            actor=supervisor,
            location_reference=None,
            type_references=("CRATE",),
        )
        assert session.id is not None
        counts.record(
            connection,
            actor=supervisor,
            session_id=session.id,
            type_reference="CRATE",
            counted=97,
        )
        counts.close_session(connection, clock, actor=supervisor, session_id=session.id)
        count_posting.post(
            connection,
            clock,
            actor=second_supervisor,
            session_id=session.id,
            on=date(2026, 11, 30),
        )

    report = audit_check.verify(depot.connection)

    assert report.ok, report.payload()


def test_a_transfer_does_not_count_in_the_receivers_opening_balance(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A crate issued in November and transferred in December is not on December's opening."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=6,
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            from_reference="ACME",
            to_reference="BORE",
            occurred_on=date(2026, 12, 3),
            quantity=6,
        )

    december = statement(
        depot, clock, supervisor, party="BORE", start=DECEMBER, end=date(2026, 12, 31)
    )

    assert december.opening_value_cents == 0
    assert december.issued_value_cents == 3000
    assert december.closing_value_cents == 3000


def test_a_reversed_return_does_not_count_the_lot_twice(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A return reversed in December must not put the lot in November's opening again."""
    with depot.transaction() as connection:
        issue = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=5,
        )
        returned = movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 20),
            quantity=5,
        )
    with depot.transaction() as connection:
        movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=returned.id,
            reason="docket belonged to another party",
            on=date(2026, 12, 5),
        )

    november = summary.summarise(
        depot.connection, period_start=NOVEMBER, period_end=date(2026, 11, 30)
    )

    assert issue.id is not None
    assert november.opening_cents == 0
    assert november.closing_cents == 0
    december = statement(
        depot, clock, supervisor, party="ACME", start=DECEMBER, end=date(2026, 12, 31)
    )
    assert december.opening_value_cents == 0
    assert december.issued_value_cents == 2500
    assert december.closing_value_cents == 2500


def test_a_statement_whose_closing_disagrees_with_the_lots_is_refused(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The check the module docstring promises: the two ways of counting must agree."""
    with depot.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 11, 5),
            quantity=4,
        )
        # a lot nothing in the period accounts for: exactly the drift the check is for
        connection.execute(
            """
            INSERT INTO deposit_holdings
                (id, party_id, type_id, issue_movement_id, rate_cents, quantity_issued,
                 quantity_outstanding, issued_on, acquired_on, closed_on)
            SELECT 'hld-999999', party_id, type_id,
                   (SELECT id FROM movements WHERE kind = 'intake' LIMIT 1),
                   rate_cents, 3, 3, '2026-11-10', '2026-11-10', NULL
            FROM deposit_holdings LIMIT 1
            """
        )

    with pytest.raises(StoreError) as raised:
        statement(depot, clock, supervisor, party="ACME", start=NOVEMBER, end=date(2026, 11, 30))

    assert raised.value.code == "statement.closing_mismatch"


def test_the_pool_balance_and_the_lots_agree_after_every_kind_of_move(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Two numbers describe the same stock, so every move has to keep them equal.

    The pool balance is what the site or a party holds; the lots are what the
    deposit is owed on. A move that touches one and not the other leaves the ledger
    with two answers about the same crates, and this walks the moves that can.
    """
    with database.transaction() as connection:
        crate, parties, returned = _two_parties_with_stock(connection, clock, supervisor)
        _agree(connection, crate, parties, "after the issue and the return")
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            from_reference="ACME",
            to_reference="BETA",
            occurred_on=date(2026, 1, 5),
            quantity=2,
        )
        _agree(connection, crate, parties, "after the transfer")
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=returned.id, reason="counted twice"
        )
        _agree(connection, crate, parties, "after the reversal")
        assert audit_check.verify(connection).ok, "a ledger that followed the rules must verify"


def test_the_statement_opening_value_and_the_exposure_are_the_same_money(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """One number is read by the statement, the other by the exposure report.

    Both answer "what does the operator owe this party", so they have to agree on
    the day after the last movement - the day a statement for that period would
    open on.
    """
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
        acme = create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme",
            role=PartyRole.CUSTOMER,
        )
        for serial in ("K-1", "K-2", "K-3"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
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
            serials=("K-1", "K-2", "K-3"),
        )
        day_after = date(2026, 1, 6)
        assert opening_value(connection, party_id=acme.id, before=day_after) == 9000
        assert exposure_cents(connection, party_id=acme.id) == 9000
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 7),
            serials=("K-1",),
        )
        later = date(2026, 1, 8)
        assert opening_value(connection, party_id=acme.id, before=later) == 6000
        assert exposure_cents(connection, party_id=acme.id) == 6000


def test_a_wrong_transfer_can_be_reversed_and_the_deposit_comes_back(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A transfer to the wrong party used to be uncorrectable.

    The ledger could reverse an issue and a return, and a transfer - the one move that
    carries a deposit from one party to another - was refused. It reverses now: the
    stock goes back, the lot it opened at the receiver closes, and the sender's lots
    reopen at their own rates and dates.
    """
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
        acme = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        beta = create_party(
            connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
        )
        for serial in ("K-1", "K-2", "K-3"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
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
            serials=("K-1", "K-2", "K-3"),
        )
        moved = movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            from_reference="ACME",
            to_reference="BETA",
            occurred_on=date(2026, 1, 8),
            serials=("K-1", "K-2"),
        )
        assert exposure_cents(connection, party_id=acme.id) == 3000
        assert exposure_cents(connection, party_id=beta.id) == 6000
        movement_reversal.reverse(
            connection, clock, actor=supervisor, movement_id=moved.id, reason="wrong party"
        )
        assert exposure_cents(connection, party_id=acme.id) == 9000
        assert exposure_cents(connection, party_id=beta.id) == 0
        held_by_beta = connection.execute(
            "SELECT COUNT(*) FROM containers WHERE holder_party_id = ?", (beta.id,)
        ).fetchone()[0]
        assert held_by_beta == 0
        with pytest.raises(RuleViolation) as caught:
            movement_reversal.reverse(
                connection, clock, actor=supervisor, movement_id=moved.id, reason="again"
            )
    assert caught.value.code == "movement.already_reversed"
    assert audit_check.verify(database.connection).ok
