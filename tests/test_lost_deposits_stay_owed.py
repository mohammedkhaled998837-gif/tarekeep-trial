"""Customers who lost stock still owe its deposit, and owing is not a fault in the book."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

from tests import test_deposit_desk
from tests.test_deposit_desk import CASH, STOCK, Desk

desk = test_deposit_desk.desk

LOSS = ("movements", "loss", *STOCK)
RUN = ("reports", "collection-run")


def chased(desk: Desk) -> dict[str, Any]:
    """The collection run as it is written out for another program."""
    return desk.read(*RUN)


def test_a_customer_who_lost_everything_is_still_chased(desk: Desk) -> None:
    desk.issue("6")
    desk.call(*LOSS, "5", "--on", "2026-12-10")
    assert "1 customer(s) to collect from, 180.00 in total" in desk.call(*RUN)
    desk.call(*LOSS, "1", "--on", "2026-12-10")
    shown = desk.call(*RUN)
    assert "nobody owes" not in shown
    assert "1 customer(s) to collect from, 180.00 in total" in shown
    reading = chased(desk)
    assert [(row["party"], row["gap_cents"]) for row in reading["parties"]] == [("ACME", 18000)]
    assert "difference -180.00" in desk.call("reports", "reconciliation")
    desk.call(*CASH, "180.00", "--collected", "--reference", "R1")
    assert "nobody owes deposit today" in desk.call(*RUN)


def test_an_aged_write_off_leaves_the_customer_on_the_run(desk: Desk) -> None:
    desk.issue("6")
    desk.call("reports", "aged-loss", "--as-of", "2027-06-30", "--apply", day="2027-06-30")
    shown = desk.call(*RUN, day="2027-06-30")
    assert "1 customer(s) to collect from, 180.00 in total" in shown


def test_a_customer_switched_off_with_a_debt_is_still_chased(desk: Desk) -> None:
    """Releases before 1.8.0 let an account close with its losses unpaid."""
    desk.issue("6")
    desk.call(*LOSS, "6", "--on", "2026-12-10")
    with closing(sqlite3.connect(desk.path)) as db, db:
        db.execute("UPDATE parties SET active = 0 WHERE code = 'ACME'")
    shown = desk.call(*RUN)
    assert "1 customer(s) to collect from, 180.00 in total" in shown
    assert "parties activate ACME" in shown
    assert chased(desk)["parties"][0]["active"] is False
    desk.call(*CASH, "180.00", "--collected", "--reference", "R1", fails=True)
    desk.call("parties", "activate", "ACME")
    desk.call(*CASH, "180.00", "--collected", "--reference", "R1")
    assert chased(desk)["parties"] == []


def test_a_customer_with_nothing_to_settle_is_not_chased(desk: Desk) -> None:
    desk.issue("6")
    desk.call(*CASH, "180.00", "--collected", "--reference", "R1")
    desk.call(*LOSS, "6", "--on", "2026-12-10")
    assert chased(desk)["parties"] == []


def paid_back_then_out_again(desk: Desk) -> None:
    """Six out and paid, all back and paid out, then six more that are not paid yet."""
    desk.issue("6")
    desk.call(*CASH, "180.00", "--collected", "--on", "2026-11-25", "--reference", "R1")
    desk.call("movements", "return", *STOCK, "6", "--on", "2026-12-01")
    assert "paid 180.00" in desk.call("parties", "pay-out", "--on", "2026-12-01")
    desk.call("movements", "issue", *STOCK, "6", "--on", "2026-12-05", "--reference", "D2")


def healthy(desk: Desk) -> None:
    desk.call("db", "verify")
    assert "unhealthy" not in desk.call("db", "healthcheck")


def test_a_loss_after_a_full_refund_is_a_debt_and_not_a_fault(desk: Desk) -> None:
    paid_back_then_out_again(desk)
    healthy(desk)
    desk.call(*LOSS, "2", "--on", "2026-12-10")
    healthy(desk)
    assert "1 customer(s) to collect from, 180.00 in total" in desk.call(*RUN)
    desk.call(*CASH, "180.00", "--collected", "--reference", "R2")
    healthy(desk)
    assert chased(desk)["parties"] == []


def test_a_count_shortage_after_a_full_refund_is_not_a_fault(desk: Desk) -> None:
    paid_back_then_out_again(desk)
    session = desk.count("4")
    desk.call("counts", "post", session)
    healthy(desk)
    assert "1 customer(s) to collect from, 180.00 in total" in desk.call(*RUN)


def test_a_refund_written_past_the_tool_is_still_a_finding(desk: Desk) -> None:
    paid_back_then_out_again(desk)
    desk.call(*LOSS, "2", "--on", "2026-12-10")
    with closing(sqlite3.connect(desk.path)) as db, db:
        db.execute(
            "INSERT INTO settlements (id, party_id, kind, amount_cents, occurred_on, "
            "recorded_at, recorded_by) SELECT 'stl-000999', party_id, 'refunded', 1, "
            "'2026-12-11', '2026-12-11T00:00:00+00:00', recorded_by FROM settlements LIMIT 1"
        )
    found = desk.call("db", "verify", fails=True)
    assert "ACME: 180.01 handed back against 180.00 collected" in found
    assert "unhealthy" in desk.call("db", "healthcheck", fails=True)
