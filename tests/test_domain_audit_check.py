"""The ledger's self-audit: the stock-side invariants and what a broken one looks like."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import movements
from tarekeep.domain.audit_check import verify
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.movement_writeoffs import quarantine, release, scrap
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError
from tarekeep.spec.enums import PartyRole, Tracking
from tarekeep.spec.models import Actor
from tarekeep.store import Database

JANUARY = date(2026, 1, 1)
AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def test_a_healthy_ledger_passes_every_check(ledger: Database) -> None:
    report = verify(ledger.connection)
    assert report.ok
    assert report.failures == 0
    assert {check.name for check in report.checks} == {
        "deliveries_follow_their_period",
        "counts_are_on_the_record",
        "counts_match_their_postings",
        "statement_lines_stay_with_their_party",
        "statement_lines_fall_inside_their_period",
        "audit_trail_runs_forwards",
        "statements_do_not_cover_the_same_days",
        "closed_counts_counted_every_line",
        "closed_periods_hold_no_movements",
        "closed_periods_hold_no_settlements",
        "statements_add_up",
        "movements_are_on_the_record",
        "movements_match_holdings",
        "movements_name_the_right_sides",
        "holdings_belong_to_customers",
        "holdings_charge_their_own_lot",
        "consumptions_take_their_lots_type",
        "consumptions_come_after_their_lots",
        "corrections_undo_the_other_kind",
        "count_lines_are_not_negative",
        "containers_follow_their_type_tracking",
        "closed_lots_are_empty",
        "closed_lots_close_after_they_open",
        "settlements_are_recorded_after_they_moved",
        "retired_containers_are_in_the_depot",
        "settlements_belong_to_customers",
        "holdings_charge_a_rate",
        "deposit_rates_are_positive",
        "posted_counts_say_they_are_posted",
        "posted_counts_counted_something",
        "pool_balances_hold_only_pooled_types",
        "promises_belong_to_customers",
        "statements_belong_to_customers",
        "holdings_match_consumptions",
        "settlements_do_not_overdraw",
        "settlement_reversals_match_their_originals",
        "settlements_are_on_the_record",
        "pooled_balances_match_lots",
        "containers_hold_the_right_role",
        "containers_match_holders",
        "pool_balances_match_movements",
        "quarantine_balances",
        "movements_are_signed",
        "liability_reads_the_same_way_twice",
        "cash_reads_the_same_way_twice",
        "payout_runs_add_up",
        "cap_overrides_are_signed",
        "cap_column_matches_the_history",
        "corrections_reverse_a_receipt",
        "settlement_corrections_follow_what_they_correct",
        "corrections_stay_with_their_party",
        "corrections_are_the_same_size_as_what_they_undo",
        "reversed_runs_are_corrected",
        "promises_are_for_trading_accounts",
        "reversals_follow_what_they_correct",
        "reversals_do_not_chain",
        "settlement_reversals_do_not_chain",
        "transfers_move_between_two_parties",
        "reversals_match_what_they_undo",
        "reversals_swap_the_two_sides",
        "reversals_name_their_original",
        "party_codes_are_unique",
        "every_type_carries_a_rate",
        "every_change_names_a_signer",
    }


def test_a_holding_that_does_not_match_its_movement_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("UPDATE deposit_holdings SET quantity_issued = 99")
    report = verify(ledger.connection)
    assert not report.ok
    found = next(check for check in report.checks if check.name == "movements_match_holdings")
    assert not found.passed
    assert "opened 99 in holdings" in found.failures[0]


def test_a_container_that_lost_its_holder_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("UPDATE containers SET holder_party_id = NULL WHERE serial = 'K-1'")
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "containers_match_holders")
    assert not found.passed
    assert "issued with no holder" in found.failures[0]


def test_a_pooled_balance_that_drifted_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("UPDATE pool_balances SET quantity = 999 WHERE party_id IS NOT NULL")
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "pool_balances_match_movements")
    assert not found.passed
    assert "movements say 15" in found.failures[0]


def test_a_pooled_location_with_no_balance_row_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("DELETE FROM pool_balances WHERE party_id IS NOT NULL")
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "pool_balances_match_movements")
    assert not found.passed


def test_an_unsigned_movement_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            "DELETE FROM audit_events WHERE entity_type = 'movement' AND entity_id = 'mov-000001'"
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "movements_are_signed")
    assert not found.passed
    assert "mov-000001" in found.failures[0]


def test_the_verify_command_reports_and_refuses_an_inconsistent_ledger(
    ledger: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 0
    assert "ledger is consistent" in capsys.readouterr().out
    with ledger.transaction() as connection:
        connection.execute("UPDATE containers SET holder_party_id = NULL WHERE serial = 'K-1'")
    assert entrypoint(["--db", str(ledger.path), "--at", AT, "db", "verify"]) == 1
    captured = capsys.readouterr()
    assert "FAIL" in captured.out
    assert "verify.inconsistent" in captured.err


def test_verify_json_payload(ledger: Database, capsys: pytest.CaptureFixture[str]) -> None:

    assert entrypoint(["--db", str(ledger.path), "--at", AT, "--json", "db", "verify"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["verification"]["ok"] is True
    assert len(payload["verification"]["checks"]) == 64


def test_a_lot_that_is_not_its_issue_less_what_left_it_is_reported(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The stored quantity is checked against the movements, not trusted."""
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
        movements.give_back(
            connection,
            clock,
            actor=supervisor,
            type_reference="KEG50",
            party_reference="ACME",
            occurred_on=date(2026, 1, 9),
            serials=("K-1",),
        )
        # The row is edited behind the ledger's back: one lot still claims stock.
        connection.execute("UPDATE deposit_holdings SET quantity_outstanding = 1")
    with database.transaction() as connection:
        report = verify(connection)
    finding = next(check for check in report.checks if check.name == "holdings_match_consumptions")
    assert not finding.passed
    assert "should be outstanding, not 1" in finding.failures[0]


def test_a_pooled_scrap_and_release_do_not_break_the_pool_balance_check(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """A healthy ledger must not fail verification after a pooled write-off.

    Both exits draw from the three damaged units.
    """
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
            name="Acme",
            role=PartyRole.CUSTOMER,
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
        quarantine(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            quantity=3,
            occurred_on=date(2026, 1, 4),
        )
        scrap(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 5),
            quantity=1,
        )
        release(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 6),
            quantity=2,
        )
        site = connection.execute(
            "SELECT quantity FROM pool_balances WHERE party_id IS NULL"
        ).fetchone()[0]
    with database.transaction() as connection:
        report = verify(connection)
    assert site == 3, "ten in, six out, three damaged, two released"
    finding = next(
        check for check in report.checks if check.name == "pool_balances_match_movements"
    )
    assert finding.passed, finding.failures


def test_a_pooled_balance_that_drifted_from_its_lots_is_reported(
    database: Database, clock: FixedClock, supervisor: Actor
) -> None:
    """The two numbers describe the same crates, so a hand edit shows up."""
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
            name="Acme",
            role=PartyRole.CUSTOMER,
        )
        movements.intake(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            occurred_on=date(2026, 1, 2),
            quantity=5,
        )
        movements.issue(
            connection,
            clock,
            actor=supervisor,
            type_reference="CRATE",
            party_reference="ACME",
            occurred_on=date(2026, 1, 3),
            quantity=5,
        )
        connection.execute(
            "UPDATE pool_balances SET quantity = quantity + 1 WHERE party_id IS NOT NULL"
        )
    with database.transaction() as connection:
        report = verify(connection)
    finding = next(check for check in report.checks if check.name == "pooled_balances_match_lots")
    assert not finding.passed
    assert "balance 6, lots 5" in finding.failures[0]


def test_a_lot_that_disagrees_with_the_book_is_a_finding(ledger: Database) -> None:
    """The book and the day reading are one number read twice; a gap is a written-around lot."""
    with ledger.transaction() as connection:
        connection.execute(
            "UPDATE deposit_holdings SET quantity_outstanding = quantity_outstanding - 1"
        )

    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "liability_reads_the_same_way_twice"
    )

    assert not found.passed
    assert "the book holds" in found.failures[0]
    assert "the day reading says" in found.failures[0]


def test_a_ledger_with_nothing_out_reads_the_same_way_twice(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("DELETE FROM holding_consumptions")
        connection.execute("DELETE FROM deposit_holdings")

    found = next(
        check
        for check in verify(ledger.connection).checks
        if check.name == "liability_reads_the_same_way_twice"
    )

    assert found.passed
    assert found.checked == 0


def test_one_invariant_can_be_asked_for_by_name(ledger: Database) -> None:
    """A ledger with one finding does not need the other eighteen checks re-run."""
    report = verify(ledger.connection, only=["movements_match_holdings"])
    assert [check.name for check in report.checks] == ["movements_match_holdings"]
    assert report.ok


def test_an_invariant_that_does_not_exist_is_refused(ledger: Database) -> None:
    with pytest.raises(InputError) as raised:
        verify(ledger.connection, only=["no_such_check"])
    assert raised.value.code == "audit.unknown_check"
    assert "movements_match_holdings" in raised.value.details["known"]


def test_a_lot_opened_for_another_type_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        keg = connection.execute("SELECT id FROM container_types WHERE code = 'KEG50'").fetchone()[
            0
        ]
        connection.execute(
            "UPDATE deposit_holdings SET type_id = ? "
            "WHERE id = (SELECT holding_id FROM holding_consumptions LIMIT 1)",
            (keg,),
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "holdings_charge_their_own_lot")
    assert not found.passed
    assert "opened by an issue" in found.failures[0]


def test_a_consumption_from_another_type_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        keg = connection.execute("SELECT id FROM container_types WHERE code = 'KEG50'").fetchone()[
            0
        ]
        connection.execute(
            "UPDATE movements SET type_id = ? "
            "WHERE id = (SELECT movement_id FROM holding_consumptions LIMIT 1)",
            (keg,),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "consumptions_take_their_lots_type"
    )
    assert not found.passed
    assert "took from lot" in found.failures[0]


def test_a_correction_of_the_same_kind_is_found(ledger: Database) -> None:
    """A collected row that "corrects" a collected row moves the cash the wrong way twice."""
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by) "
            "VALUES ('set-ok', ?, 'collected', 500, '2026-01-05', '2026-01-05T09:00:00+00:00', ?)",
            (party, signer),
        )
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by, reverses_settlement_id) "
            "VALUES ('set-bad', ?, 'collected', 500, '2026-01-06', '2026-01-06T09:00:00+00:00', ?, "
            "'set-ok')",
            (party, signer),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "corrections_undo_the_other_kind"
    )
    assert not found.passed
    assert "correction of a" in found.failures[0]


def test_a_negative_counted_line_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        crate = connection.execute(
            "SELECT id FROM container_types WHERE code = 'CRATE'"
        ).fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO count_sessions (id, status, opened_at, opened_by) "
            "VALUES ('cnt-bad', 'open', '2026-01-05T09:00:00+00:00', ?)",
            (signer,),
        )
        connection.execute(
            "INSERT INTO count_lines (session_id, position, type_id, expected_quantity, "
            "counted_quantity) VALUES ('cnt-bad', 0, ?, 0, -1)",
            (crate,),
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "count_lines_are_not_negative")
    assert not found.passed
    assert "counted -1" in found.failures[0]


def test_a_container_under_a_pooled_type_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        crate = connection.execute(
            "SELECT id FROM container_types WHERE code = 'CRATE'"
        ).fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO containers (id, serial, type_id, state, acquired_on, created_at, "
            "created_by) VALUES ('con-bad', 'C-1', ?, 'in_depot', '2026-01-01', "
            "'2026-01-01T09:00:00+00:00', ?)",
            (crate, signer),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "containers_follow_their_type_tracking"
    )
    assert not found.passed
    assert "C-1: registered under CRATE" in found.failures[0]


def test_a_settlement_against_a_carrier_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        carrier = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute("UPDATE parties SET role = 'carrier' WHERE id = ?", (carrier,))
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by) "
            "VALUES ('set-carrier', ?, 'collected', 500, '2026-01-05', "
            "'2026-01-05T09:00:00+00:00', ?)",
            (carrier, signer),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "settlements_belong_to_customers"
    )
    assert not found.passed
    assert "against ACME (carrier)" in found.failures[0]


def test_a_lot_charged_at_nothing_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("UPDATE deposit_holdings SET rate_cents = 0")
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "holdings_charge_a_rate")
    assert not found.passed
    assert "charged at 0" in found.failures[0]


def test_a_rate_row_at_nothing_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            "UPDATE deposit_rates SET deposit_cents = 0 "
            "WHERE id = (SELECT id FROM deposit_rates ORDER BY id LIMIT 1)"
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "deposit_rates_are_positive")
    assert not found.passed
    assert "a rate of 0" in found.failures[0]


def test_a_count_marked_posted_without_a_time_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        crate = connection.execute(
            "SELECT id FROM container_types WHERE code = 'CRATE'"
        ).fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO count_sessions (id, status, opened_at, opened_by) "
            "VALUES ('cnt-posted', 'posted', '2026-01-05T09:00:00+00:00', ?)",
            (signer,),
        )
        connection.execute(
            "INSERT INTO count_lines (session_id, position, type_id, expected_quantity, "
            "counted_quantity) VALUES ('cnt-posted', 0, ?, 0, 0)",
            (crate,),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "posted_counts_say_they_are_posted"
    )
    assert not found.passed
    assert "posted with posted_at None" in found.failures[0]


def test_a_promise_made_to_a_carrier_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        carrier = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        crate = connection.execute(
            "SELECT id FROM container_types WHERE code = 'CRATE'"
        ).fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute("UPDATE parties SET role = 'carrier' WHERE id = ?", (carrier,))
        connection.execute(
            "INSERT INTO reservations (id, party_id, type_id, quantity, pickup_on, expires_on, "
            "status, created_at, created_by) VALUES ('res-bad', ?, ?, 2, '2026-01-05', "
            "'2026-01-06', 'open', '2026-01-04T09:00:00+00:00', ?)",
            (carrier, crate, signer),
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "promises_belong_to_customers")
    assert not found.passed
    assert "promised to ACME (carrier)" in found.failures[0]


def test_a_statement_issued_to_a_carrier_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        carrier = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute("UPDATE parties SET role = 'carrier' WHERE id = ?", (carrier,))
        connection.execute(
            "INSERT INTO statements (id, party_id, period_start, period_end, status, "
            "opening_value_cents, issued_value_cents, refunded_value_cents, "
            "forfeited_value_cents, closing_value_cents, generated_at, generated_by) "
            "VALUES ('stm-bad', ?, '2026-01-01', '2026-01-31', 'draft', 0, 0, 0, 0, 0, "
            "'2026-01-05T09:00:00+00:00', ?)",
            (carrier, signer),
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "statements_belong_to_customers")
    assert not found.passed
    assert "issued to ACME (carrier)" in found.failures[0]


def test_a_closed_lot_with_stock_out_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            "UPDATE deposit_holdings SET closed_on = '2026-01-05' "
            "WHERE id = (SELECT id FROM deposit_holdings ORDER BY id LIMIT 1)"
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "closed_lots_are_empty")
    assert not found.passed
    assert "still out" in found.failures[0]


def test_a_container_retired_while_out_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute("UPDATE containers SET retired_on = '2026-01-05' WHERE serial = 'K-1'")
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "retired_containers_are_in_the_depot"
    )
    assert not found.passed
    assert "K-1: retired on 2026-01-05 while" in found.failures[0]


def test_a_pool_balance_for_a_serial_type_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        keg = connection.execute("SELECT id FROM container_types WHERE code = 'KEG50'").fetchone()[
            0
        ]
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, NULL, 1)", (keg,)
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "pool_balances_hold_only_pooled_types"
    )
    assert not found.passed
    assert "a pool balance for a serial type" in found.failures[0]


def test_a_posted_count_with_no_lines_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO count_sessions (id, status, opened_at, opened_by, posted_at, posted_by) "
            "VALUES ('cnt-empty', 'posted', '2026-01-05T09:00:00+00:00', ?, "
            "'2026-01-06T09:00:00+00:00', ?)",
            (signer, signer),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "posted_counts_counted_something"
    )
    assert not found.passed
    assert "cnt-empty: posted with no lines" in found.failures[0]


def test_a_return_with_a_receiver_is_found(ledger: Database) -> None:
    """A return goes back to the depot: it cannot name a party receiving the stock."""
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        connection.execute("UPDATE movements SET to_party_id = ? WHERE kind = 'return'", (party,))
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "movements_name_the_right_sides")
    assert not found.passed
    assert "return names from=" in found.failures[0]


def test_a_lot_closed_before_it_opened_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            "UPDATE deposit_holdings SET closed_on = '2025-12-01' "
            "WHERE id = (SELECT id FROM deposit_holdings ORDER BY id LIMIT 1)"
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "closed_lots_close_after_they_open"
    )
    assert not found.passed
    assert "but issued 2026-01-01" in found.failures[0]


def test_a_settlement_recorded_before_it_moved_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by) "
            "VALUES ('set-early', ?, 'collected', 500, '2026-02-01', "
            "'2026-01-20T09:00:00+00:00', ?)",
            (party, signer),
        )
    report = verify(ledger.connection)
    found = next(
        check
        for check in report.checks
        if check.name == "settlements_are_recorded_after_they_moved"
    )
    assert not found.passed
    assert "recorded 2026-01-20" in found.failures[0]


def test_a_statement_line_outside_the_period_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        crate = connection.execute(
            "SELECT id FROM container_types WHERE code = 'CRATE'"
        ).fetchone()[0]
        movement = connection.execute("SELECT id FROM movements ORDER BY id LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO statements (id, party_id, period_start, period_end, status, "
            "opening_value_cents, issued_value_cents, refunded_value_cents, "
            "forfeited_value_cents, closing_value_cents, generated_at, generated_by) "
            "VALUES ('stm-line', ?, '2026-01-01', '2026-01-31', 'draft', 0, 0, 0, 0, 0, "
            "'2026-02-01T09:00:00+00:00', ?)",
            (party, signer),
        )
        connection.execute(
            "INSERT INTO statement_lines (statement_id, position, movement_id, occurred_on, "
            "kind, type_id, quantity, value_cents) "
            "VALUES ('stm-line', 0, ?, '2026-03-05', 'issue', ?, 1, 500)",
            (movement, crate),
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "statement_lines_fall_inside_their_period"
    )
    assert not found.passed
    assert "2026-03-05 outside 2026-01-01..2026-01-31" in found.failures[0]


def test_an_audit_row_written_into_the_past_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        first = connection.execute(
            "SELECT position, at FROM audit_events ORDER BY position LIMIT 1 OFFSET 1"
        ).fetchone()
        connection.execute(
            "UPDATE audit_events SET at = '2000-01-01T00:00:00+00:00' WHERE position = ?",
            (first[0],),
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "audit_trail_runs_forwards")
    assert not found.passed
    assert "stamped 2000-01-01" in found.failures[0]


def test_a_consumption_before_its_lot_opened_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        connection.execute(
            "UPDATE movements SET occurred_on = '2025-12-01' "
            "WHERE id = (SELECT movement_id FROM holding_consumptions LIMIT 1)"
        )
    report = verify(ledger.connection)
    found = next(
        check for check in report.checks if check.name == "consumptions_come_after_their_lots"
    )
    assert not found.passed
    assert "takes from lot" in found.failures[0]


def test_a_cap_that_disagrees_with_its_history_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute("UPDATE parties SET deposit_limit_cents = 5000 WHERE id = ?", (party,))
        connection.execute(
            "INSERT INTO party_deposit_limits (id, party_id, limit_cents, effective_from, "
            "recorded_at, recorded_by) VALUES ('lim-bad', ?, 8000, '2026-01-01', "
            "'2026-01-01T09:00:00+00:00', ?)",
            (party, signer),
        )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "cap_column_matches_the_history")
    assert not found.passed
    assert "party row says 50.00, history says 80.00" in found.failures[0]


def test_a_correction_of_a_correction_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        for name, kind, day, reverses in (
            ("set-in", "collected", "2026-01-05", None),
            ("set-out", "refunded", "2026-01-06", "set-in"),
            ("set-again", "collected", "2026-01-07", "set-out"),
        ):
            connection.execute(
                "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
                "recorded_at, recorded_by, reverses_settlement_id) "
                "VALUES (?, ?, ?, 500, ?, ?, ?, ?)",
                (name, party, kind, day, f"{day}T09:00:00+00:00", signer, reverses),
            )
    report = verify(ledger.connection)
    found = next(check for check in report.checks if check.name == "corrections_reverse_a_receipt")
    assert not found.passed
    assert "which is itself a correction" in found.failures[0]


def test_a_part_correction_is_found(ledger: Database) -> None:
    with ledger.transaction() as connection:
        party = connection.execute("SELECT id FROM parties WHERE code = 'ACME'").fetchone()[0]
        signer = connection.execute("SELECT id FROM actors LIMIT 1").fetchone()[0]
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by) VALUES ('set-in', ?, 'collected', 500, '2026-01-05', "
            "'2026-01-05T09:00:00+00:00', ?)",
            (party, signer),
        )
        connection.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by, reverses_settlement_id) VALUES ('set-part', ?, 'refunded', "
            "200, '2026-01-06', '2026-01-06T09:00:00+00:00', ?, 'set-in')",
            (party, signer),
        )
    report = verify(ledger.connection)
    found = next(
        check
        for check in report.checks
        if check.name == "corrections_are_the_same_size_as_what_they_undo"
    )
    assert not found.passed
    assert "2.00 against a receipt of 5.00" in found.failures[0]
