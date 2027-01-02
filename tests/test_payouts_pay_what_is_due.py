"""A pay-out run pays what is due, and its dry run says exactly what it will do."""

from __future__ import annotations

from tests import test_deposit_desk
from tests.test_deposit_desk import STOCK, Desk

desk = test_deposit_desk.desk

PAST = ("parties", "pay-out", "--on", "2026-12-05")


def credit(desk: Desk) -> None:
    """Ten kegs paid and three of them back, so 90.00 is due from the first of December."""
    desk.issue()
    desk.collect()
    desk.call("movements", "return", *STOCK, "3", "--on", "2026-12-01")


def test_a_run_dated_back_pays_nothing_that_was_used_up_since(desk: Desk) -> None:
    credit(desk)
    desk.call("movements", "issue", *STOCK, "3", "--on", "2026-12-10", "--reference", "D2")
    dry = desk.read(*PAST, "--dry-run")
    assert (dry["total_cents"], dry["rows"]) == (0, [])
    for extra in ((), ("--note", "November run")):
        assert desk.read(*PAST, *extra)["run"] is None
    assert desk.read("parties", "show", "ACME")["cash"]["held_cents"] == 30000


def test_a_run_dated_back_pays_the_part_that_is_still_due(desk: Desk) -> None:
    credit(desk)
    desk.call("movements", "issue", *STOCK, "1", "--on", "2026-12-10", "--reference", "D2")
    dry = desk.read(*PAST, "--dry-run")
    paid = desk.read(*PAST)
    assert dry["total_cents"] == paid["total_cents"] == 6000
    assert dry["rows"] == paid["rows"]
    assert desk.read("parties", "pay-out", "--dry-run")["total_cents"] == 0


def test_the_dry_run_refuses_what_the_run_refuses(desk: Desk) -> None:
    credit(desk)
    desk.call("periods", "close", "--from", "2026-12-01", "--to", "2026-12-10")
    refused = desk.call(*PAST, fails=True)
    assert "2026-12-05" in refused
    dry = desk.call(*PAST, "--dry-run", fails=True)
    assert dry.splitlines()[-1] == refused.splitlines()[-1]


def test_a_run_is_taken_back_after_one_refund_was(desk: Desk) -> None:
    credit(desk)
    desk.call("parties", "add", "NORTH", "North Foods")
    line = ("--party", "NORTH", "--type", "KEG", "--quantity", "2")
    desk.call("movements", "issue", *line, "--on", "2026-11-25", "--reference", "D2")
    desk.call("parties", "settle", "NORTH", "--collected", "--amount", "60.00")
    desk.call("movements", "return", *line, "--on", "2026-12-01")
    run = desk.read("parties", "pay-out")["run"]
    listed = desk.read("parties", "settlements", "ACME")["settlements"]
    refund = next(row["id"] for row in listed if row["kind"] == "refunded")
    desk.call("parties", "reverse-settlement", refund, "--reason", "never handed over")
    back = ("parties", "reverse-pay-out", run, "--reason", "bank sent it back")
    assert desk.read(*back)["reversed_cents"] == 6000
    assert desk.read("parties", "pay-out", "--dry-run")["total_cents"] == 15000
    assert f"every refund of {run} was already taken back" in desk.call(*back, fails=True)
    desk.call("db", "verify")
