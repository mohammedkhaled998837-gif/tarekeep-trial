"""Disputes on statements: raising one, deciding it, and the correction after."""

from __future__ import annotations

from datetime import date

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import movements, overview, statement_disputes, statements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor, Statement, StatementDispute
from tarekeep.store import Database

TODAY = date(2026, 12, 27)


@pytest.fixture
def issued(database: Database, clock: FixedClock, supervisor: Actor) -> tuple[Database, Statement]:
    """One customer with an issued statement for December."""
    with database.transaction() as connection:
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
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="ACME",
            name="Acme Bakeries",
            role=PartyRole.CUSTOMER,
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 12, 1),
            quantity=50,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 12, 2),
            quantity=10,
        )
        statement = statements.generate(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
        )
    return database, statement


def _raise(
    depot: Database, clock: FixedClock, actor: Actor, statement: Statement, reason: str = "count"
) -> StatementDispute:
    assert statement.id is not None
    with depot.transaction() as connection:
        return statement_disputes.raise_dispute(
            connection,
            clock,
            actor=actor,
            statement_reference=statement.id,
            reason=reason,
        )


def test_a_dispute_is_recorded_against_the_statement(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued

    raised = _raise(depot, clock, supervisor, statement, "we returned 20, not 10")

    assert raised.id.startswith("dsp-")
    assert raised.status == statement_disputes.OPEN
    assert raised.statement_id == statement.id
    assert raised.reason == "we returned 20, not 10"


def test_a_second_open_dispute_on_the_same_statement_is_refused(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    _raise(depot, clock, supervisor, statement)

    with pytest.raises(RuleViolation) as raised:
        _raise(depot, clock, supervisor, statement)

    assert raised.value.code == "dispute.already_open"


def test_an_empty_reason_is_refused(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued

    with pytest.raises(InputError) as raised:
        _raise(depot, clock, supervisor, statement, "   ")

    assert raised.value.code == "input.missing_reason"


def test_a_replaced_statement_cannot_be_disputed(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    assert statement.id is not None
    with depot.transaction() as connection:
        statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=statement.id,
            reason="late return",
            require_stale=False,
        )

    with pytest.raises(RuleViolation) as raised:
        _raise(depot, clock, supervisor, statement)

    assert raised.value.code == "dispute.statement_replaced"


def test_an_unknown_statement_is_refused(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, _ = issued

    with pytest.raises(NotFoundError), depot.transaction() as connection:
        statement_disputes.raise_dispute(
            connection,
            clock,
            actor=supervisor,
            statement_reference="stm-999999",
            reason="wrong",
        )


def test_upholding_a_dispute_asks_for_the_correction(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        resolved = statement_disputes.resolve_dispute(
            connection,
            clock,
            actor=supervisor,
            reference=raised.id,
            upheld=True,
            note="checked the docket, customer is right",
        )
        pending = statement_disputes.needing_correction(connection)

    assert resolved.status == statement_disputes.UPHELD
    assert resolved.resolution_note == "checked the docket, customer is right"
    assert [item.id for item in pending] == [raised.id]


def test_the_correction_takes_the_dispute_off_the_follow_up_list(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    assert statement.id is not None
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection,
            clock,
            actor=supervisor,
            reference=raised.id,
            upheld=True,
            note="customer is right",
        )
        statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=statement.id,
            reason="corrected after the dispute",
            require_stale=False,
        )
        pending = statement_disputes.needing_correction(connection)

    assert pending == []


def test_rejecting_a_dispute_leaves_the_statement_alone(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        resolved = statement_disputes.resolve_dispute(
            connection,
            clock,
            actor=supervisor,
            reference=raised.id,
            upheld=False,
            note="the dockets match the statement",
        )
        pending = statement_disputes.needing_correction(connection)

    assert resolved.status == statement_disputes.REJECTED
    assert pending == []


def test_a_resolved_dispute_cannot_be_decided_again(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection, clock, actor=supervisor, reference=raised.id, upheld=False, note="no"
        )
        with pytest.raises(RuleViolation) as error:
            statement_disputes.resolve_dispute(
                connection, clock, actor=supervisor, reference=raised.id, upheld=True, note="yes"
            )

    assert error.value.code == "dispute.already_resolved"


def test_the_open_ones_are_counted_for_the_morning_screen(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued

    with depot.transaction() as connection:
        assert statement_disputes.open_count(connection) == 0
    _raise(depot, clock, supervisor, statement)
    assert statement_disputes.open_count(depot.connection) == 1


def test_the_list_can_be_narrowed_by_status_and_party(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        assert [item.id for item in statement_disputes.disputes(connection, status="open")] == [
            raised.id
        ]
        assert statement.id is not None
        party_id = statement_disputes.party_of(connection, statement.id)
        assert [item.id for item in statement_disputes.disputes(connection, party_id=party_id)] == [
            raised.id
        ]
        assert statement_disputes.disputes(connection, status="upheld") == []


def test_an_open_dispute_wants_a_person_on_the_morning_screen(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    raised = _raise(depot, clock, supervisor, statement)

    found = overview.overview(depot.connection, as_of=TODAY)

    assert found.open_disputes == 1
    assert "statements disputes" in " ".join(found.attention)

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection,
            clock,
            actor=supervisor,
            reference=raised.id,
            upheld=False,
            note="dockets match",
        )

    assert overview.overview(depot.connection, as_of=TODAY).open_disputes == 0


def test_a_correction_answers_the_dispute_it_was_asked_for(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    assert statement.id is not None
    raised = _raise(depot, clock, supervisor, statement, "we returned 20, not 10")

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection,
            clock,
            actor=supervisor,
            reference=raised.id,
            upheld=True,
            note="dockets agree",
        )
        dispute = statement_disputes.require_upholdable(
            connection, dispute_reference=raised.id, statement_id=statement.id
        )
        reason = statement_disputes.reason_for_correction(connection, dispute)
        corrected = statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=statement.id,
            reason=reason,
            require_stale=False,
        )
        assert corrected.id is not None
        statement_disputes.mark_corrected(
            connection,
            clock,
            actor=supervisor,
            dispute=dispute,
            statement_id=corrected.id,
        )
        linked = statement_disputes.require_dispute(connection, raised.id)
        pending = statement_disputes.needing_correction(connection)

    assert linked.corrected_by == corrected.id
    assert pending == []
    assert raised.id in reason
    assert "dockets agree" in reason


def test_a_correction_cannot_answer_a_rejected_dispute(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    assert statement.id is not None
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection, clock, actor=supervisor, reference=raised.id, upheld=False, note="no"
        )
        with pytest.raises(RuleViolation) as error:
            statement_disputes.require_upholdable(
                connection, dispute_reference=raised.id, statement_id=statement.id
            )

    assert error.value.code == "dispute.not_upheld"


def test_a_correction_cannot_answer_another_statements_dispute(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    assert statement.id is not None
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection, clock, actor=supervisor, reference=raised.id, upheld=True, note="yes"
        )
        with pytest.raises(RuleViolation) as error:
            statement_disputes.require_upholdable(
                connection, dispute_reference=raised.id, statement_id="stm-000999"
            )

    assert error.value.code == "dispute.other_statement"


def test_a_dispute_cannot_be_corrected_twice(
    issued: tuple[Database, Statement], clock: FixedClock, supervisor: Actor
) -> None:
    depot, statement = issued
    assert statement.id is not None
    raised = _raise(depot, clock, supervisor, statement)

    with depot.transaction() as connection:
        statement_disputes.resolve_dispute(
            connection, clock, actor=supervisor, reference=raised.id, upheld=True, note="yes"
        )
        dispute = statement_disputes.require_upholdable(
            connection, dispute_reference=raised.id, statement_id=statement.id
        )
        corrected = statements.supersede(
            connection,
            clock,
            actor=supervisor,
            statement_id=statement.id,
            reason="first correction",
            require_stale=False,
        )
        assert corrected.id is not None
        statement_disputes.mark_corrected(
            connection,
            clock,
            actor=supervisor,
            dispute=dispute,
            statement_id=corrected.id,
        )
        with pytest.raises(RuleViolation) as error:
            statement_disputes.require_upholdable(
                connection, dispute_reference=raised.id, statement_id=statement.id
            )

    assert error.value.code == "dispute.already_corrected"
