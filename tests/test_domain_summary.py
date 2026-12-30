"""The period summary: what the book was worth at each end, and what moved it."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import (
    movement_reversal,
    movements,
    period_review,
    periods,
    settlements,
    summary,
)
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.movement_writeoffs import write_off
from tarekeep.domain.parties import create_party, set_deposit_limit
from tarekeep.domain.payout_runs import pay_out
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
JAN_END = date(2026, 1, 31)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def depot(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """A keg issued in January and a second one issued in February."""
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
            connection, clock, actor=supervisor, code="ACME", name="Acme", role=PartyRole.CUSTOMER
        )
        for serial in ("K-1", "K-2"):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference="KEG50",
                acquired_on=JANUARY,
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
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 2, 5),
            serials=("K-2",),
        )
    return database


def test_the_summary_carries_both_balances(depot: Database) -> None:
    """January opens at nothing, closes at one keg; February opens at that one."""
    january = summary.summarise(
        depot.connection, period_start=JANUARY, period_end=date(2026, 1, 31)
    )
    assert january.opening_cents == 0
    assert january.closing_cents == 3000
    assert january.moved_cents == 3000
    assert january.movements == 1
    assert january.by_kind == {"issue": 1}
    february = summary.summarise(
        depot.connection, period_start=date(2026, 2, 1), period_end=date(2026, 2, 28)
    )
    assert february.opening_cents == 3000
    assert february.closing_cents == 6000


def test_a_loss_shows_in_both_the_balance_and_the_loss_line(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        write_off(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
    found = summary.summarise(depot.connection, period_start=JANUARY, period_end=date(2026, 1, 31))
    assert found.loss_quantity == 1
    assert found.loss_cents == 3000
    assert found.closing_cents == 0, "the keg was written off, so nothing is outstanding"


def test_a_reversed_period_is_refused(depot: Database) -> None:
    with pytest.raises(InputError) as caught:
        summary.summarise(
            depot.connection, period_start=date(2026, 2, 1), period_end=date(2026, 1, 1)
        )
    assert caught.value.code == "report.period_out_of_order"


def test_the_command_prints_the_summary(
    depot: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "reports",
                "summary",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "opening     0.00" in output
    assert "closing     30.00" in output
    assert "movements   1 (1 containers)" in output


def test_the_summary_can_be_written_as_json(
    depot: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "summary.json"
    assert (
        entrypoint(
            [
                "--db",
                str(depot.path),
                "--at",
                AT,
                "reports",
                "summary",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
                "--out",
                str(target),
            ]
        )
        == 0
    )
    assert "wrote" in capsys.readouterr().out
    payload = json.loads(target.read_text())
    assert payload["closing_cents"] == 3000
    assert payload["by_kind"] == {"issue": 1}


def test_the_summary_counts_the_late_changes_the_review_lists(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """One number, one home: the summary counts what periods changes reports."""
    with depot.transaction() as connection:
        closed = periods.close(
            connection, clock, actor=supervisor, period_start=JANUARY, period_end=JAN_END
        )
        periods.reopen(
            connection, clock, actor=supervisor, period_reference=closed.id, reason="late docket"
        )
    clock.advance(3600)
    with depot.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1",),
        )
        listed = period_review.post_close_changes(connection)
        found = summary.summarise(connection, period_start=JANUARY, period_end=JAN_END)
    assert len(listed) == 1
    assert found.late_changes == len(listed)


def test_the_summary_says_what_was_paid_back_and_what_was_let_past_a_cap(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A period end that says what the book was worth has to say what left it, too."""
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=9000,
            occurred_on=date(2026, 3, 1),
        )
    with depot.transaction() as connection:
        pay_out(connection, clock, actor=supervisor, on=date(2026, 3, 2))

    found = summary.summarise(
        depot.connection, period_start=date(2026, 3, 1), period_end=date(2026, 3, 31)
    )

    assert found.payout_runs == 1
    assert found.payout_cents == 3000
    assert found.refundable_cents == 0
    assert found.payload()["payout_cents"] == 3000


def test_the_summary_counts_the_caps_that_were_set_aside(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-3",
            type_reference="KEG50",
            acquired_on=date(2026, 3, 1),
        )
        set_deposit_limit(
            connection,
            clock,
            actor=supervisor,
            reference="ACME",
            limit_cents=1000,
            effective_from=date(2026, 1, 1),
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 3, 3),
            serials=("K-3",),
            over_cap="owner approved",
        )

    found = summary.summarise(
        depot.connection, period_start=date(2026, 3, 1), period_end=date(2026, 3, 31)
    )

    assert found.overrides == 1


def test_the_summary_counts_the_movements_the_period_corrected(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with depot.transaction() as connection:
        register(
            connection,
            clock,
            actor=supervisor,
            serial="K-4",
            type_reference="KEG50",
            acquired_on=date(2026, 3, 1),
        )
        original = movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 3, 3),
            serials=("K-4",),
        )
    with depot.transaction() as connection:
        movement_reversal.reverse(
            connection,
            clock,
            actor=supervisor,
            movement_id=original.id,
            reason="wrong party",
            on=date(2026, 3, 4),
        )

    found = summary.summarise(
        depot.connection, period_start=date(2026, 3, 1), period_end=date(2026, 3, 31)
    )

    assert found.reversals == 1
    assert found.payload()["reversals"] == 1
