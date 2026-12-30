"""Statements: the arithmetic of a party's deposit balance over a period."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, statements
from tarekeep.domain.container_types import change_rate, create_type
from tarekeep.domain.containers import register
from tarekeep.domain.movement_writeoffs import write_off
from tarekeep.domain.parties import create_party
from tarekeep.errors import NotFoundError, RuleViolation, StoreError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Party
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
FEBRUARY = date(2026, 2, 1)
MARCH = date(2026, 3, 1)


@pytest.fixture
def operator_setup(database: Database, clock: FixedClock, supervisor: Actor) -> Party:
    """One customer, one keg type and three registered kegs."""
    with database.transaction() as connection:
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="KEG50",
            name="Fifty litre keg",
            tracking=Tracking.SERIAL,
            deposit_cents=3000,
            effective_from=JANUARY,
        )
        create_party(
            connection, clock, actor=supervisor, code="BETA", name="Beta", role=PartyRole.CUSTOMER
        )
        customer = create_party(
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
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
    return customer


def test_statement_adds_up_the_period(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1", "K-2"),
        )
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
        january = statements.build(
            connection,
            party_id=operator_setup.id,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        february = statements.build(
            connection,
            party_id=operator_setup.id,
            period_start=FEBRUARY,
            period_end=date(2026, 2, 28),
        )
    assert january.opening_value_cents == 0
    assert january.issued_value_cents == 6000
    assert january.refunded_value_cents == 3000
    assert january.closing_value_cents == 3000
    assert [line.kind.value for line in january.lines] == ["issue", "return"]
    assert february.opening_value_cents == 3000
    assert february.issued_value_cents == 0
    assert february.refunded_value_cents == 0
    assert february.closing_value_cents == 3000


def test_statement_values_each_lot_at_its_own_rate(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1",),
        )
        change_rate(
            connection,
            clock,
            actor=supervisor,
            reference="KEG50",
            deposit_cents=3500,
            effective_from=FEBRUARY,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 2, 5),
            serials=("K-2",),
        )
        quarter = statements.build(
            connection,
            party_id=operator_setup.id,
            period_start=JANUARY,
            period_end=date(2026, 3, 31),
        )
    assert quarter.issued_value_cents == 6500
    assert quarter.closing_value_cents == 6500


def test_a_loss_is_forfeited_not_refunded(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1", "K-2"),
        )
        write_off(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 10),
            serials=("K-1",),
        )
        january = statements.build(
            connection,
            party_id=operator_setup.id,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert january.issued_value_cents == 6000
    assert january.forfeited_value_cents == 3000
    assert january.refunded_value_cents == 0
    assert january.closing_value_cents == 3000


def test_a_transfer_is_a_refund_to_the_sender_and_an_issue_to_the_receiver(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        beta = create_party(
            connection, clock, actor=supervisor, code="GAMMA", name="Gamma", role=PartyRole.CUSTOMER
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1", "K-2"),
        )
        movements.hand_over(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            from_reference="ACME",
            to_reference="GAMMA",
            occurred_on=date(2026, 1, 15),
            serials=("K-2",),
        )
        sender = statements.build(
            connection,
            party_id=operator_setup.id,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        receiver = statements.build(
            connection,
            party_id=beta.id,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert sender.issued_value_cents == 6000
    assert sender.refunded_value_cents == 3000
    assert sender.closing_value_cents == 3000
    assert receiver.issued_value_cents == 3000
    assert receiver.closing_value_cents == 3000


def test_generate_records_the_statement_and_refuses_an_overlap(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        issued = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert issued.id == "stm-000001"
    assert issued.status == "issued"
    stored = statements.find(database.connection, issued.id)
    assert stored.closing_value_cents == 0
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=date(2026, 1, 15),
            period_end=date(2026, 2, 15),
        )
    assert caught.value.code == "statement.overlap"
    assert caught.value.details["statement"] == "stm-000001"


def test_a_backwards_period_is_refused(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        statements.build(
            connection,
            party_id=operator_setup.id,
            period_start=FEBRUARY,
            period_end=JANUARY,
        )
    assert caught.value.code == "statement.backwards_period"


def test_an_operator_may_not_issue_statements(
    database: Database, clock: FixedClock, operator: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection, pytest.raises(RuleViolation) as caught:
        statements.generate(
            connection,
            clock,
            actor=operator,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert caught.value.code == "actor.not_permitted"


def test_an_auditor_may_issue_statements(
    database: Database, clock: FixedClock, auditor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        issued = statements.generate(
            connection,
            clock,
            actor=auditor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert issued.id is not None


def test_a_drifted_ledger_refuses_to_produce_a_statement(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 5),
            serials=("K-1",),
        )
        # A movement written without consuming the holding is exactly the drift
        # the second arithmetic route exists to catch.
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at)
            VALUES ('mov-000999', 'return',
                    (SELECT id FROM container_types WHERE code = 'KEG50'), 1,
                    ?, NULL, '2026-01-20', NULL, NULL, ?, '2026-01-20T09:00:00+00:00')
            """,
            (operator_setup.id, supervisor.id),
        )
        with pytest.raises(StoreError) as caught:
            statements.build(
                connection,
                party_id=operator_setup.id,
                period_start=JANUARY,
                period_end=date(2026, 1, 31),
            )
    assert caught.value.code == "statement.movement_mismatch"
    assert caught.value.details["movement"] == "mov-000999"
    assert caught.value.details["side"] == "consumed"


def test_unknown_statement_is_a_refusal(database: Database) -> None:
    with pytest.raises(NotFoundError) as caught:
        statements.find(database.connection, "stm-000404")
    assert caught.value.code == "statement.unknown"


def test_statements_for_a_party_are_listed_newest_first(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=FEBRUARY,
            period_end=date(2026, 2, 28),
        )
    listed = statements.for_party(database.connection, party_id=operator_setup.id)
    assert [statement.period_start for statement in listed] == [FEBRUARY, JANUARY]
    assert all(statement.lines == () for statement in listed)


def test_superseding_replaces_a_statement_with_the_current_ledger(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        original = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
        replacement = statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=original.id or "",
            reason="docket 4411 was recorded late",
        )
        previous = statements.find(connection, original.id or "")
    assert replacement.id == "stm-000002"
    assert replacement.closing_value_cents == 3000
    assert previous.status == "superseded"
    row = database.connection.execute(
        "SELECT superseded_by FROM statements WHERE id = ?", (original.id,)
    ).fetchone()
    assert row["superseded_by"] == replacement.id


def test_the_replacement_blocks_a_second_statement_for_the_same_days(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        original = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=original.id or "",
            reason="recount",
        )
        with pytest.raises(RuleViolation) as caught:
            statements.generate(
                connection,
                clock,
                actor=supervisor,
                party_reference="ACME",
                period_start=JANUARY,
                period_end=date(2026, 1, 31),
            )
    assert caught.value.code == "statement.overlap"
    assert caught.value.details["statement"] == "stm-000002"


def test_superseding_needs_a_reason(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        original = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        with pytest.raises(RuleViolation) as caught:
            statements.supersede(
                connection,
                clock,
                actor=supervisor,
                statement_id=original.id or "",
                reason="   ",
            )
    assert caught.value.code == "statement.missing_reason"


def test_a_superseded_statement_cannot_be_superseded_again(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        original = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=original.id or "",
            reason="recount",
        )
        with pytest.raises(RuleViolation) as caught:
            statements.supersede(
                connection,
                clock,
                actor=supervisor,
                statement_id=original.id or "",
                reason="again",
            )
    assert caught.value.code == "statement.not_issued"


def test_generate_for_all_covers_every_party_and_skips_the_covered_ones(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        first = statements.generate_for_all(
            connection,
            clock,
            actor=supervisor,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
        second = statements.generate_for_all(
            connection,
            clock,
            actor=supervisor,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert len(first.created) == 2
    assert first.skipped == ()
    assert first.failed == ()
    assert second.created == ()
    assert {party for party, _code in second.skipped} == {"ACME", "BETA"}


def test_a_failing_party_does_not_stop_the_batch(
    database: Database, clock: FixedClock, supervisor: Actor, operator_setup: Party
) -> None:
    with database.transaction() as connection:
        # A movement with no holding behind it makes one party's ledger refuse.
        connection.execute(
            """
            INSERT INTO movements
                (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
                 reference, note, actor_id, recorded_at)
            VALUES ('mov-000900', 'issue',
                    (SELECT id FROM container_types WHERE code = 'KEG50'), 1,
                    NULL, ?, '2026-01-10', NULL, NULL, ?, '2026-01-10T09:00:00+00:00')
            """,
            (operator_setup.id, supervisor.id),
        )
        outcome = statements.generate_for_all(
            connection,
            clock,
            actor=supervisor,
            period_start=JANUARY,
            period_end=date(2026, 1, 31),
        )
    assert [party for party, _code in outcome.failed] == ["ACME"]
    assert outcome.failed[0][1] == "statement.movement_mismatch"
    assert len(outcome.created) == 1
