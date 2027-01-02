"""Counter operations across a close, using the public commands and stored ledger."""

from __future__ import annotations

import csv
import json
import shlex
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock
from tarekeep.domain import actors, container_types, movements, parties, pool_balances, settlements
from tarekeep.domain.audit_check import verify
from tarekeep.domain.movement_writeoffs import write_off
from tarekeep.spec.enums import ActorRole, PartyRole, Tracking
from tarekeep.store.migrations import MIGRATIONS, apply_migrations

NOVEMBER = ("--from", "2026-11-01", "--to", "2026-11-30")
STOCK = ("--party", "ACME", "--type", "KEG", "--quantity")
CASH = ("parties", "settle", "ACME", "--amount")
DAY = "2026-12-20"


@dataclass
class Desk:
    path: Path
    capture: pytest.CaptureFixture[str]

    def call(self, *args: str, day: str = DAY, actor: str = "Desk", fails: bool = False) -> str:
        self.capture.readouterr()
        code = entrypoint(
            ["--db", str(self.path), "--at", day + "T12:00:00+00:00", "--actor", actor, *args]
        )
        result = self.capture.readouterr()
        assert (code != 0) == fails, (args, result)
        return result.out + result.err

    def read(self, *args: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self.call("--json", *args))
        return data

    def issue(self, quantity: str = "10") -> str:
        result = self.read(
            "movements", "issue", *STOCK, quantity, "--on", "2026-11-25", "--reference", "D1"
        )
        return str(result["movement"]["id"])

    def collect(self) -> None:
        self.call(*CASH, "300.00", "--collected", "--on", "2026-11-25")

    def count(self, quantity: str) -> str:
        opened = self.call("counts", "open", "--at-party", "ACME", "--type", "KEG", actor="Stock")
        session = opened.split()[1]
        self.call(
            "counts", "record", session, "--type", "KEG", "--counted", quantity, actor="Stock"
        )
        self.call("counts", "close", session, actor="Stock")
        return session


@pytest.fixture
def desk(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Desk:
    db = tmp_path / "cash.sqlite"
    assert (
        entrypoint(
            [
                "--db",
                str(db),
                "--at",
                "2026-01-01T12:00:00+00:00",
                "actors",
                "add",
                "Desk",
                "--role",
                "supervisor",
            ]
        )
        == 0
    )
    counter = Desk(db, capsys)
    counter.call("actors", "add", "Stock", "--role", "supervisor", day="2026-01-01")
    counter.call(
        "types",
        "add",
        "KEG",
        "Steel keg",
        "--tracking",
        "pooled",
        "--deposit",
        "30.00",
        "--from",
        "2026-01-01",
        day="2026-01-01",
    )
    counter.call("parties", "add", "ACME", "Acme Depot", day="2026-01-01")
    counter.call(
        "movements",
        "intake",
        "--type",
        "KEG",
        "--quantity",
        "100",
        "--on",
        "2026-01-01",
        day="2026-01-01",
    )
    return counter


def test_forfeiture_agrees_with_every_payout_surface(desk: Desk) -> None:
    desk.issue()
    desk.collect()
    desk.call("movements", "loss", *STOCK, "4", "--on", "2026-11-27")
    desk.call("movements", "return", *STOCK, "6", "--on", "2026-11-28")
    page = desk.read("statements", "generate", "--party", "ACME", *NOVEMBER)["statement"]
    assert page["forfeited_value_cents"] == 12000
    assert page["refunded_value_cents"] == 18000
    assert desk.read("parties", "show", "ACME")["refundable_cents"] == 18000
    book = desk.read("reports", "reconciliation")
    assert (book["held_cents"], book["forfeited_cents"], book["difference_cents"]) == (
        18000,
        12000,
        18000,
    )
    before = desk.read("reports", "reconciliation", "--as-of", "2026-11-26")
    assert (before["held_cents"], before["forfeited_cents"], before["owed_cents"]) == (
        30000,
        0,
        30000,
    )
    assert desk.read("reports", "refunds")["total_cents"] == 18000
    assert desk.read("reports", "refund-ready")["held_cents"] == 18000
    assert desk.read("reports", "party-credit")["excess_cents"] == 18000
    assert desk.read("reports", "summary", *NOVEMBER)["refundable_cents"] == 18000
    summary = desk.read("reports", "deposit-summary", "--since", "2026-11-01")["summary"]
    assert (summary["held_cents"], summary["forfeited_cents"], summary["gap_cents"]) == (
        18000,
        12000,
        18000,
    )
    desk.call(*CASH, "300.00", "--refunded", fails=True)
    assert desk.read("parties", "pay-out", "--dry-run")["total_cents"] == 18000
    assert desk.read("parties", "pay-out")["total_cents"] == 18000
    assert desk.read("reports", "refunds")["total_cents"] == 0
    assert desk.read("reports", "reconciliation", "--as-of", "2026-11-26") == before


@pytest.mark.parametrize("quantity", [8, 12])
@pytest.mark.parametrize("closed", [False, True])
def test_correct_quantity_preserves_age_price_and_closed_figures(
    desk: Desk, quantity: int, closed: bool
) -> None:
    original = desk.issue()
    desk.collect()
    desk.call("types", "rate", "KEG", "--deposit", "35.00", "--from", "2026-12-15")
    rates = desk.call("types", "list", day="2026-12-01")
    assert "30.00" in rates and "35.00 from 2026-12-15" in rates
    if closed:
        desk.call("periods", "close", *NOVEMBER)
        error = desk.call(
            "movements", "reverse", original, "--reason", "wrong quantity", fails=True
        )
        assert "correct-quantity" in error
    previous = desk.read("reports", "summary", *NOVEMBER)
    replacement = desk.read(
        "movements",
        "correct-quantity",
        original,
        "--quantity",
        str(quantity),
        "--reason",
        "checked docket",
    )["movement"]
    assert replacement["occurred_on"] == (DAY if closed else "2026-11-25")
    if closed:
        assert desk.read("reports", "summary", *NOVEMBER) == previous
    expected = 3000 * quantity
    collection = desk.read("reports", "collection-rate", "--since", "2026-11-01")["collection"]
    assert collection["charged_cents"] == expected
    by_type = desk.read("reports", "type-months", "--since", "2026-11-01")["rows"]
    # A closed November keeps its charge, and December carries the difference.
    months = [expected - 30000, 30000] if closed else [expected]
    assert [item["value_cents"] for item in by_type] == months
    assert desk.read("parties", "show", "ACME")["holding"]["deposit_cents"] == expected
    assert desk.read("reports", "reconciliation", "--as-of", "2026-11-30")["owed_cents"] == (
        30000 if closed else expected
    )
    with closing(sqlite3.connect(desk.path)) as db:
        lot = db.execute(
            "SELECT issued_on,acquired_on,rate_cents FROM deposit_holdings "
            "WHERE issue_movement_id=?",
            (replacement["id"],),
        ).fetchone()
        assert lot == ("2026-11-25", replacement["occurred_on"], 3000)
    desk.call("movements", "return", *STOCK, str(quantity))
    assert desk.read("reports", "refunds")["total_cents"] == 30000


def test_aged_write_off_recovery_and_late_payment(desk: Desk) -> None:
    desk.issue()
    desk.call("reports", "set", "aged_loss.days", "5")
    run = desk.read("reports", "aged-loss", "--as-of", "2026-11-30", "--apply")["run"]
    assert run["value_cents"] == 30000
    assert desk.read("reports", "aged-loss", "--apply")["run"]["quantity"] == 0
    desk.call("movements", "loss", *STOCK, "10", fails=True)
    desk.call(*CASH, "300.00", "--collected")
    assert desk.read("reports", "refunds")["total_cents"] == 0
    desk.call("periods", "close", *NOVEMBER)
    earlier = desk.read("reports", "reconciliation", "--as-of", "2026-11-30")
    loss = run["movements"][0]
    assert loss in desk.call("movements", "return", *STOCK, "10", fails=True)
    desk.call("movements", "reverse", loss, "--on", DAY, "--reason", "found")
    desk.call("movements", "reverse", loss, "--on", DAY, "--reason", "again", fails=True)
    assert desk.read("reports", "reconciliation", "--as-of", "2026-11-30") == earlier
    assert desk.read("reports", "reconciliation")["forfeited_cents"] == 0
    desk.call("movements", "return", *STOCK, "10")
    page = desk.read(
        "statements", "generate", "--party", "ACME", "--from", "2026-12-01", "--to", DAY
    )["statement"]
    assert page["forfeited_value_cents"] == -30000
    assert page["issued_value_cents"] == page["closing_value_cents"] == 0
    assert desk.read("parties", "pay-out")["total_cents"] == 30000
    with closing(sqlite3.connect(desk.path)) as connection:
        connection.row_factory = sqlite3.Row
        assert verify(connection).ok


def test_count_shortage_and_damaged_return_have_different_cash_effects(desk: Desk) -> None:
    desk.issue()
    desk.collect()
    desk.call("counts", "post", desk.count("6"))
    assert "--allow-duplicate" in desk.call("movements", "loss", *STOCK, "4", fails=True)
    desk.call("movements", "damage", *STOCK, "6")
    assert desk.read("reports", "refunds")["total_cents"] == 18000
    assert desk.read("reports", "reconciliation")["forfeited_cents"] == 12000


def test_count_cannot_repeat_an_intervening_docket_or_be_repeated_by_one(desk: Desk) -> None:
    session = desk.count("10")
    desk.issue()
    assert "count.stock_changed" in desk.call("counts", "post", session, fails=True)
    desk.call("counts", "cancel", session, "--reason", "stock changed")
    assert desk.read("reports", "unposted-counts")["count"] == 0
    desk.call("counts", "post", desk.count("14"))
    assert "--allow-duplicate" in desk.call(
        "movements", "issue", *STOCK, "4", "--reference", "D2", fails=True
    )
    assert desk.read("parties", "show", "ACME")["holding"]["quantity"] == 14


def test_receipt_cancellation_does_not_become_a_refund(desk: Desk) -> None:
    desk.issue()
    desk.call("movements", "return", *STOCK, "10")
    receipt = (*CASH, "1050.00", "--collected", "--reference", "R10")
    original = desk.read(*receipt)["settlement"]["id"]
    refusal = desk.call(*receipt, fails=True)
    assert original in refusal and "--allow-duplicate" in refusal
    desk.call("parties", "reverse-settlement", original, "--reason", "wrong account")
    desk.call(*receipt)
    payment = desk.read(*CASH, "50.00", "--refunded")["settlement"]["id"]
    receipt_path = str(desk.path.with_suffix(".html"))
    page = desk.read("letters", "receipt", payment, "--out", receipt_path)
    assert page["held_cents"] == 100000
    handover = desk.read("letters", "handover", "--out", str(desk.path.with_name("shift.html")))
    assert (handover["collected_cents"], handover["refunded_cents"]) == (105000, 5000)
    assert desk.read("reports", "refund-ready")["held_cents"] == 100000
    assert desk.read("reports", "refunds")["total_cents"] == 100000
    since = ("--since", "2026-11-01")
    for report, group, options in (
        ("settlement-clerk", "actors", since),
        ("cash-flow", "parties", since),
        ("deposit-balance", "parties", ()),
        ("party-value", "parties", ()),
    ):
        row = desk.read("reports", report, *options)[group][0]
        assert (row["collected_cents"], row["refunded_cents"]) == (105000, 5000)
    assert desk.read("reports", "refund-gap", *since)["count"] == 1
    assert desk.read("reports", "refund-runway", *since)["parties"][0]["held_cents"] == 100000
    assert desk.read("reports", "refunds", "--over-days", "10")["total_cents"] == 0


def test_receipt_and_payout_corrections_obey_the_cutoff(desk: Desk) -> None:
    desk.call(*CASH, "12.00", "--collected", "--on", "2026-11-02")
    run = desk.read("parties", "pay-out", "--on", "2026-11-10")["run"]
    csv_path = desk.path.with_suffix(".csv")
    assert "12.00 paid out" in desk.call("reports", "payouts", "--out", str(csv_path))
    with csv_path.open(encoding="utf-8", newline="") as handle:
        header, row = csv.reader(handle)
    assert len(header) == len(row) == 6
    desk.call("parties", "reverse-pay-out", run, "--on", DAY, "--reason", "bank rejected")
    assert desk.read("reports", "payouts", "--until", "2026-11-30")["total_cents"] == 1200
    assert desk.read("reports", "payouts")["total_cents"] == 0
    assert desk.read("reports", "refunds")["total_cents"] == 1200


def test_duplicate_dockets_and_advance_refund_reason(desk: Desk) -> None:
    original = desk.issue()
    duplicate = desk.call("movements", "issue", *STOCK, "10", "--reference", "D1", fails=True)
    assert original in duplicate and "--allow-duplicate" in duplicate
    desk.collect()
    assert "--note" in desk.call(*CASH, "12.00", "--refunded", fails=True)
    desk.call(*CASH, "12.00", "--refunded", "--note", "Advance against outstanding stock")
    returned = ("movements", "return", *STOCK, "5", "--reference", "D1")
    first = desk.read(*returned)["movement"]["id"]
    assert first in desk.call(*returned, fails=True)
    desk.call(*returned, "--allow-duplicate")
    assert desk.read("parties", "pay-out")["total_cents"] == 28800


def test_only_the_party_with_a_late_movement_needs_a_new_statement(desk: Desk) -> None:
    desk.call("parties", "add", "BETA", "Beta Depot", day="2026-11-25")
    for customer in ("ACME", "BETA"):
        desk.call(
            "movements",
            "issue",
            "--party",
            customer,
            "--type",
            "KEG",
            "--quantity",
            "2",
            "--on",
            "2026-11-25",
            day="2026-11-25",
        )
    for code in ("ACME", "BETA"):
        desk.call("statements", "generate", "--party", code, *NOVEMBER, day="2026-12-01")
    desk.call(
        "movements",
        "return",
        "--party",
        "BETA",
        "--type",
        "KEG",
        "--quantity",
        "2",
        "--on",
        "2026-11-28",
    )
    stale = desk.read("statements", "stale")["stale"]
    assert [item["statement_id"] for item in stale] == ["stm-000002"]
    assert "statement.current" in desk.call(
        "statements", "supersede", "stm-000001", "--reason", "late movement", fails=True
    )


def test_clearance_commands_can_be_used_in_order(desk: Desk) -> None:
    desk.issue()
    desk.collect()
    desk.call("statements", "generate", "--party", "ACME", *NOVEMBER)
    error = desk.call("parties", "deactivate", "ACME", fails=True)
    assert "ACME" in error and "stm-000001" in error
    commands = error.split("Clear in order:\n")[-1].strip().splitlines()
    assert desk.read("parties", "show", "ACME")["clearance"] == commands
    assert len(commands) == 3
    for command in commands[:2]:
        desk.call(*shlex.split(command))
    assert "party.open_statement" in desk.call("parties", "deactivate", "ACME", fails=True)
    assert shlex.split(commands[2])[:2] == ["statements", "close"]
    desk.call(*shlex.split(commands[2]))
    desk.call("parties", "deactivate", "ACME")


@pytest.mark.parametrize("wrong", ["20261102", "2026-W45-1"])
def test_only_calendar_dates_are_accepted_in_commands_and_imports(desk: Desk, wrong: str) -> None:
    assert "YYYY-MM-DD" in desk.call("reports", "refunds", "--as-of", wrong, fails=True)
    path = desk.path.with_suffix(".csv")
    path.write_text(
        f"occurred_on,kind,type,quantity,party\n{wrong},issue,KEG,2,ACME\n", encoding="utf-8-sig"
    )
    assert "YYYY-MM-DD" in desk.call("ledger", "import-movements", str(path), fails=True)
    assert "abc" in desk.call("reports", "party-mix", "--min", "abc", fails=True)


def test_all_imports_accept_excel_utf8_and_crlf(desk: Desk) -> None:
    path = desk.path.with_suffix(".csv")
    for target, rows, options in (
        ("parties", "code,name,role\nBETA,Beta Depot,customer", ()),
        (
            "types",
            "code,name,tracking,deposit\nBIN,Large bin,serial,12.00",
            ("--from", "2026-01-01"),
        ),
        ("containers", "serial,type,acquired\nBIN-1,BIN,2026-01-01", ("--acquired", "2026-01-01")),
        ("movements", "occurred_on,kind,type,quantity,party\n2026-11-25,issue,KEG,3,BETA", ()),
    ):
        path.write_text(rows + "\n", encoding="utf-8-sig", newline="\r\n")
        desk.call("ledger", "import-" + target, str(path), *options)
    opened = desk.call("counts", "open", "--at-party", "BETA", "--type", "KEG", actor="Stock")
    path.write_text("type,counted\nKEG,3\n", encoding="utf-8-sig", newline="\r\n")
    assert "recorded 1" in desk.call(
        "counts", "import", opened.split()[1], str(path), actor="Stock"
    )
    assert desk.read("parties", "show", "BETA")["holding"]["deposit_cents"] == 9000


def test_move_a_receipt_to_the_right_party_after_close(desk: Desk) -> None:
    desk.call("parties", "add", "BETA", "Beta Depot")
    receipt = ("--collected", "--amount", "15.00", "--reference", "R1")
    original = desk.read("parties", "settle", "ACME", *receipt, "--on", "2026-11-02")["settlement"][
        "id"
    ]
    desk.call("periods", "close", *NOVEMBER)
    activity = ("reports", "activity", "--since", "2026-11-01", "--party", "ACME")
    before = desk.read(*activity, "--until", "2026-11-30")
    error = desk.call(
        "parties", "reverse-settlement", original, "--reason", "wrong party", fails=True
    )
    desk.call(*shlex.split(error.split("To correct it today use ")[-1]))
    desk.call("parties", "settle", "BETA", *receipt)
    desk.call("parties", "settle", "BETA", *receipt, "--allow-duplicate")
    assert desk.read(*activity, "--until", "2026-11-30") == before
    assert before["cash_collected_cents"] == 1500
    assert desk.read(*activity)["cash_collected_cents"] == 0
    assert desk.read("reports", "refunds", "--party", "ACME")["total_cents"] == 0
    assert desk.read("reports", "refunds", "--party", "BETA")["total_cents"] == 3000


def test_bad_upward_correction_rolls_back_the_whole_replacement(desk: Desk) -> None:
    original = desk.issue()
    desk.call(
        "movements",
        "correct-quantity",
        original,
        "--quantity",
        "101",
        "--reason",
        "docket",
        fails=True,
    )
    assert desk.read("parties", "show", "ACME")["holding"]["quantity"] == 10
    desk.call("movements", "correct-quantity", original, "--quantity", "12", "--reason", "docket")
    assert desk.read("parties", "show", "ACME")["holding"]["deposit_cents"] == 36000


def test_recover_an_aged_serial_after_close(desk: Desk) -> None:
    desk.call(
        "types",
        "add",
        "BIN",
        "Bin",
        "--tracking",
        "serial",
        "--deposit",
        "12.00",
        "--from",
        "2026-01-01",
    )
    desk.call("containers", "register", "BIN-1", "--type", "BIN", "--acquired", "2026-01-01")
    unit = ("--party", "ACME", "--type", "BIN", "--serial", "BIN-1")
    desk.call("movements", "issue", *unit, "--on", "2026-01-05")
    desk.call(*CASH, "12.00", "--collected", "--on", "2026-01-05")
    run = desk.read("reports", "aged-loss", "--as-of", "2026-11-30", "--apply")["run"]
    loss = run["movements"][0]
    desk.call("periods", "close", *NOVEMBER)
    assert loss in desk.call("movements", "return", *unit, fails=True)
    reversal = desk.read("movements", "reverse", loss, "--reason", "found")["movement"]
    assert reversal["occurred_on"] == DAY
    desk.call("movements", "return", *unit)
    assert desk.read("reports", "refunds")["total_cents"] == 1200


def test_one_recovery_reopens_two_original_prices(desk: Desk) -> None:
    desk.issue("2")
    desk.call("types", "rate", "KEG", "--from", "2026-11-26", "--deposit", "35.00")
    desk.call("movements", "issue", *STOCK, "3", "--on", "2026-11-26")
    loss = desk.read("movements", "loss", *STOCK, "4", "--on", "2026-11-27")["movement"]["id"]
    assert desk.read("reports", "reconciliation")["forfeited_cents"] == 13000
    desk.call("movements", "reverse", loss, "--reason", "stock found", "--on", DAY)
    desk.call("movements", "return", *STOCK, "2")
    book = desk.read("reports", "reconciliation")
    assert (book["forfeited_cents"], book["owed_cents"]) == (0, 10500)


def test_upgrade_keeps_old_receipts_and_prices_legacy_aged_loss_once(clock: FixedClock) -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        apply_migrations(db, clock, MIGRATIONS[:29])
        day = date(2026, 1, 1)
        actor = actors.create_actor(
            db, clock, name="Desk", role=ActorRole.SUPERVISOR, created_by=None
        )
        party = parties.create_party(
            db, clock, actor=actor, code="ACME", name="Depot", role=PartyRole.CUSTOMER
        )
        keg = container_types.create_type(
            db,
            clock,
            actor=actor,
            code="KEG",
            name="Steel keg",
            tracking=Tracking.POOLED,
            deposit_cents=3000,
            effective_from=day,
        )
        movements.intake(
            db, clock, actor=actor, type_reference=keg.id, quantity=10, occurred_on=day
        )
        movements.issue(
            db,
            clock,
            actor=actor,
            type_reference=keg.id,
            party_reference=party.id,
            quantity=10,
            occurred_on=day,
        )
        receipt = settlements.record(
            db,
            clock,
            actor=actor,
            party_reference=party.id,
            amount_cents=30000,
            kind="collected",
            occurred_on=day,
        )
        write_off(
            db,
            clock,
            actor=actor,
            type_reference=keg.id,
            party_reference=party.id,
            quantity=4,
            occurred_on=clock.now().date(),
            reference="aged 30 days",
        )
        # The old batch left four written-off kegs in custody.
        pool_balances.adjust(db, type_id=keg.id, party_id=party.id, delta=4)
        db.execute(
            "INSERT INTO aged_loss_runs VALUES ('old',?,30,0,1,4,12000,?,?)",
            (clock.now().date().isoformat(), actor.id, clock.now().isoformat()),
        )
        assert apply_migrations(db, clock) == [30, 31, 32]
        assert apply_migrations(db, clock) == []
        assert settlements.require(db, receipt.id) == receipt
        balance = settlements.position(db, party_id=party.id)
        assert (balance.held_cents, balance.forfeited_cents, balance.liability_cents) == (
            18000,
            12000,
            18000,
        )
        assert pool_balances.balance_at(db, type_id=keg.id, party_id=party.id) == 6


def test_quantity_is_put_right_after_part_of_it_came_back(desk: Desk) -> None:
    """Twenty were typed, five came back, and the docket turns out to say something else."""
    original = desk.issue("20")
    desk.call(*CASH, "600.00", "--collected", "--on", "2026-11-25")
    desk.call("movements", "return", *STOCK, "5", "--on", "2026-11-28")
    desk.call("types", "rate", "KEG", "--deposit", "35.00", "--from", "2026-12-15")
    desk.call("periods", "close", *NOVEMBER)
    previous = desk.read("reports", "summary", *NOVEMBER)
    refusal = desk.call(
        "movements", "reverse", original, "--reason", "19 went", "--on", DAY, fails=True
    )
    assert f"movements correct-quantity {original}" in refusal
    # The totals are always those of the docket, whatever was corrected before.
    for quantity, refundable in (("19", 18000), ("21", 12000), ("20", 15000)):
        correction = ("correct-quantity", original, "--quantity", quantity, "--reason", "recount")
        desk.call("movements", *correction)
        assert desk.read("reports", "refunds")["total_cents"] == refundable
        assert "already recorded" in desk.call("movements", *correction, fails=True)
    assert "only 15 still out" in desk.call(
        "movements",
        "correct-quantity",
        original,
        "--quantity",
        "2",
        "--reason",
        "recount",
        fails=True,
    )
    assert desk.read("reports", "summary", *NOVEMBER) == previous
    with closing(sqlite3.connect(desk.path)) as db:
        lots = db.execute("SELECT DISTINCT rate_cents, issued_on FROM deposit_holdings").fetchall()
    assert lots == [(3000, "2026-11-25")]


def test_stock_handed_over_can_be_passed_on_and_returned(desk: Desk) -> None:
    """A carrier, and a customer who got the kegs from another one, can both give them up."""
    desk.issue()
    desk.call("parties", "add", "HAUL", "Haulage", "--role", "carrier")
    desk.call("parties", "add", "BETA", "Beta Bar")
    desk.call("parties", "add", "YARD", "Other yard", "--role", "depot")
    move = ("movements", "transfer", "--type", "KEG", "--quantity")
    desk.call(*move, "4", "--from", "ACME", "--to", "HAUL", "--on", "2026-12-10")
    desk.call("db", "verify")
    desk.call(*move, "3", "--from", "HAUL", "--to", "BETA", "--on", "2026-12-11")
    assert "is a depot" in desk.call(
        *move, "1", "--from", "ACME", "--to", "YARD", "--on", DAY, fails=True
    )
    back = ("movements", "return", "--type", "KEG", "--quantity")
    early = desk.call(*back, "3", "--party", "BETA", "--on", "2026-12-10", fails=True)
    assert "first held KEG on 2026-12-11" in early
    desk.call(*back, "3", "--party", "BETA", "--on", "2026-12-12")
    desk.call(*back, "1", "--party", "HAUL", "--on", "2026-12-12")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 18000
    desk.call("db", "verify")


def test_the_same_money_without_a_receipt_number_asks_first(desk: Desk) -> None:
    first = (*CASH, "50.00", "--collected", "--on", "2026-11-25")
    desk.call(*first)
    assert "50.00 collected already recorded as stl-000001" in desk.call(*first, fails=True)
    desk.call(*CASH, "50.00", "--collected", "--on", "2026-11-26")
    desk.call(*first, "--reference", "R7")
    desk.call(*first, "--allow-duplicate")
    assert desk.read("parties", "settlements", "ACME")["position"]["held_cents"] == 20000


@pytest.mark.parametrize("report", ["type-demand", "issue-size", "issue-frequency"])
def test_a_corrected_issue_is_counted_once(desk: Desk, report: str) -> None:
    """Ten were typed and eight went: every count of issues says one issue of eight."""
    original = desk.issue()
    desk.call("movements", "correct-quantity", original, "--quantity", "8", "--reason", "docket")
    lost = desk.read("movements", "loss", *STOCK, "3", "--on", "2026-12-01")["movement"]["id"]
    desk.call("movements", "reverse", lost, "--reason", "found")
    text = json.dumps(desk.read("reports", report, "--since", "2026-11-01", "--until", DAY))
    assert '"issues": 1' in text
    assert '"issues": 2' not in text


def test_return_rate_and_price_changes_read_only_what_really_moved(desk: Desk) -> None:
    original = desk.issue()
    desk.call("types", "rate", "KEG", "--deposit", "35.00", "--from", "2026-12-15")
    desk.call("movements", "correct-quantity", original, "--quantity", "8", "--reason", "docket")
    desk.call("movements", "return", *STOCK, "4", "--on", "2026-12-01")
    desk.call("movements", "issue", *STOCK, "5", "--on", "2026-12-16")
    window = ("--since", "2026-11-01", "--until", DAY)
    row = desk.read("reports", "type-return-rate", *window)
    assert '"issued": 13' in json.dumps(row)
    assert '"returned": 4' in json.dumps(row)
    prices = desk.call("reports", "rate-changes", "--from", "2026-01-01", "--to", DAY)
    lines = [line.split() for line in prices.splitlines() if line.startswith("KEG")]
    assert [(line[1], line[-1]) for line in lines] == [("2026-01-01", "8"), ("2026-12-15", "5")]


def test_the_page_of_what_came_back_leaves_a_correction_out(desk: Desk, tmp_path: Path) -> None:
    original = desk.issue()
    desk.call("periods", "close", *NOVEMBER)
    desk.call("movements", "correct-quantity", original, "--quantity", "8", "--reason", "docket")
    page = tmp_path / "back.html"
    desk.call("movements", "return", *STOCK, "3", "--on", DAY)
    desk.call(
        "letters",
        "intake-receipt",
        "--party",
        "ACME",
        "--since",
        "2026-12-01",
        "--until",
        DAY,
        "--out",
        str(page),
    )
    text = page.read_text(encoding="utf-8")
    assert "90.00" in text
    assert "300.00" not in text
