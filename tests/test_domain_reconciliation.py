"""The reconciliation report: cash held against deposit owed, firm-wide.

Two halves of one deposit live in different tables, and until now they were only
read together one party at a time. These tests drive the command from the parser,
because a report nobody can type is a report nobody has.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movements, settlements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.parties import create_party, require_party
from tarekeep.domain.reconciliation import reconcile
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


@pytest.fixture
def ledger(database: Database, clock: FixedClock, supervisor: Actor) -> Database:
    """ACME holds two kegs and paid 100.00; BETA holds a crate and paid nothing."""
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
        create_type(
            connection,
            clock,
            actor=supervisor,
            code="CRATE",
            name="Bakery crate",
            tracking=Tracking.SERIAL,
            deposit_cents=500,
            effective_from=JANUARY,
        )
        for code, name in (("ACME", "Acme"), ("BETA", "Beta Foods")):
            create_party(
                connection,
                clock,
                actor=supervisor,
                code=code,
                name=name,
                role=PartyRole.CUSTOMER,
            )
        for serial, type_code in (("K-1", "KEG50"), ("K-2", "KEG50"), ("C-1", "CRATE")):
            register(
                connection,
                clock,
                actor=supervisor,
                serial=serial,
                type_reference=type_code,
                acquired_on=JANUARY,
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
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="BETA",
            occurred_on=date(2026, 1, 6),
            serials=("C-1",),
        )
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind="collected",
            amount_cents=10000,
            occurred_on=date(2026, 1, 5),
        )
    return database


def test_the_two_halves_are_reported_per_party(ledger: Database) -> None:
    found = reconcile(ledger.connection)
    assert [(row.party_code, row.held_cents, row.owed_cents) for row in found.rows] == [
        ("ACME", 10000, 6000),
        ("BETA", 0, 500),
    ]
    assert [row.difference_cents for row in found.rows] == [4000, -500]
    assert found.held_cents == 10000
    assert found.owed_cents == 6500
    assert found.difference_cents == 3500
    assert not found.balanced


def test_only_differences_hides_the_parties_that_agree(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    with ledger.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="BETA",
            kind="collected",
            amount_cents=500,
            occurred_on=date(2026, 1, 6),
        )
    assert [row.party_code for row in reconcile(ledger.connection).rows] == ["ACME", "BETA"]
    assert [row.party_code for row in reconcile(ledger.connection, only_differences=True).rows] == [
        "ACME"
    ]


def test_the_report_prints_the_gap_and_its_total(
    ledger: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "reports", "reconciliation"]) == 0
    printed = capsys.readouterr().out
    assert "ACME" in printed
    assert "40.00" in printed
    assert "-5.00" in printed
    assert "total held 100.00, owed 65.00, difference 35.00" in printed


def test_the_report_can_be_read_as_json(
    ledger: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    code = entrypoint(["--db", str(ledger.path), "--at", AT, "--json", "reports", "reconciliation"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["difference_cents"] == 3500
    assert payload["parties_out"] == 2
    assert payload["balanced"] is False
    assert [party["code"] for party in payload["parties"]] == ["ACME", "BETA"]


def test_the_only_differences_flag_reaches_the_command(
    ledger: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    with ledger.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="BETA",
            kind="collected",
            amount_cents=500,
            occurred_on=date(2026, 1, 6),
        )
    code = entrypoint(
        [
            "--db",
            str(ledger.path),
            "--at",
            AT,
            "--json",
            "reports",
            "reconciliation",
            "--only-differences",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert [party["code"] for party in payload["parties"]] == ["ACME"]


def test_the_report_agrees_with_the_commands_that_own_each_number(
    ledger: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    """One number, one home: the report reads the position and the exposure."""
    party_id = require_party(ledger.connection, "ACME").id
    found = reconcile(ledger.connection)
    row = next(row for row in found.rows if row.party_code == "ACME")
    assert row.held_cents == settlements.cash_held(ledger.connection, party_id=party_id)
    assert row.held_cents == settlements.position(ledger.connection, party_id=party_id).held_cents


def test_a_balanced_ledger_says_so(database: Database, capsys: pytest.CaptureFixture[str]) -> None:
    assert entrypoint(["--db", str(database.path), "--at", AT, "reports", "reconciliation"]) == 0
    printed = capsys.readouterr().out
    assert "total held 0.00, owed 0.00, difference 0.00" in printed
    assert "the two halves agree" in printed


def test_the_reference_lists_the_new_command() -> None:
    reference = (Path(__file__).resolve().parent.parent / "docs-commands.md").read_text(
        encoding="utf-8"
    )
    assert "`tarekeep reports reconciliation`" in reference


def test_the_rows_can_be_written_as_csv(
    ledger: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "reconciliation.csv"
    code = entrypoint(
        [
            "--db",
            str(ledger.path),
            "--at",
            AT,
            "--json",
            "reports",
            "reconciliation",
            "--out",
            str(target),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["written"] == str(target)
    written = target.read_text(encoding="utf-8").splitlines()
    assert written[0] == "code,name,held,forfeited,owed,difference"
    assert written[1].startswith("ACME,Acme,100.00,0.00,60.00,40.00")
    assert len(written) == 3


def test_refunds_due_lists_the_parties_holding_cash_with_nothing_out(
    ledger: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """ACME holds cash and stock; once the stock comes home, only the cash is left."""
    with ledger.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1", "K-2"),
        )
    assert [row.party_code for row in reconcile(ledger.connection, refunds_due=True).rows] == [
        "ACME"
    ]


def test_refunds_due_reaches_the_command(
    ledger: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    with ledger.transaction() as connection:
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 20),
            serials=("K-1", "K-2"),
        )
    code = entrypoint(
        [
            "--db",
            str(ledger.path),
            "--at",
            AT,
            "--json",
            "reports",
            "reconciliation",
            "--refunds-due",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert [party["code"] for party in payload["parties"]] == ["ACME"]
    assert payload["parties"][0]["owed_cents"] == 0
    assert payload["parties"][0]["held_cents"] == 10000


def test_one_party_can_be_asked_for_by_name(
    ledger: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    """A clerk checking one party gets that party, not the whole book."""
    code = entrypoint(
        [
            "--db",
            str(ledger.path),
            "--at",
            AT,
            "--json",
            "reports",
            "reconciliation",
            "--party",
            "BETA",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert [party["code"] for party in payload["parties"]] == ["BETA"]
    assert payload["parties"][0]["difference_cents"] == -500


def test_a_party_with_nothing_out_is_still_shown_when_asked_for_by_name(
    ledger: Database, clock: FixedClock, supervisor: Actor, capsys: pytest.CaptureFixture[str]
) -> None:
    """Naming a party is a question about it: an empty answer is still an answer."""
    with ledger.transaction() as connection:
        create_party(
            connection,
            clock,
            actor=supervisor,
            code="GAMMA",
            name="Gamma",
            role=PartyRole.CUSTOMER,
        )
    code = entrypoint(
        [
            "--db",
            str(ledger.path),
            "--at",
            AT,
            "--json",
            "reports",
            "reconciliation",
            "--party",
            "GAMMA",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert [party["code"] for party in payload["parties"]] == ["GAMMA"]
    assert payload["parties"][0]["held_cents"] == 0
    assert payload["balanced"] is True


def test_the_report_counts_the_parties_that_do_not_agree(ledger: Database) -> None:
    """Both parties are out here: one holds more cash than it owes, one the reverse."""
    found = reconcile(ledger.connection)
    assert found.parties_out == 2
    assert reconcile(ledger.connection, only_differences=True).parties_out == 2


def test_reconciling_a_past_day_reads_both_halves_on_that_day(
    depot: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """Cash collected after the day must not explain a gap that was there before it."""
    with depot.transaction() as connection:
        settlements.record(
            connection,
            clock,
            actor=supervisor,
            party_reference="ACME",
            kind=settlements.COLLECTED,
            amount_cents=5000,
            occurred_on=date(2026, 12, 10),
        )

    before = reconcile(depot.connection, on=date(2026, 12, 9))
    after = reconcile(depot.connection, on=date(2026, 12, 10))

    assert before.held_cents == 0
    assert after.held_cents == 5000


def test_reconciling_today_still_matches_the_position(depot: Database) -> None:
    today = reconcile(depot.connection)

    assert today.held_cents == 0
    assert today.balanced is True
