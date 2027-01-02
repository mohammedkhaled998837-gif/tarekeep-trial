"""Two records of one customer become one, and the book reads the same before and after."""

from __future__ import annotations

import json
import shlex
import sqlite3
from contextlib import closing
from typing import Any

import pytest

from tests import test_deposit_desk
from tests.test_deposit_desk import NOVEMBER, STOCK, Desk

TWIN = ("--party", "TWIN", "--type", "KEG", "--quantity")
MERGE = ("parties", "merge", "TWIN", "ACME")


@pytest.fixture
def twins(desk: Desk) -> Desk:
    """A second record of the same customer, keyed by mistake."""
    desk.call("parties", "add", "TWIN", "Acme Depot Ltd", day="2026-01-01")
    return desk


desk = test_deposit_desk.desk


def merged(twins: Desk) -> None:
    """Merge, after a dry run that says it will work, and audit the result."""
    preview = twins.read(*MERGE, "--dry-run")["preview"]
    assert preview["blocked"] is None
    twins.call(*MERGE, "--confirm")
    twins.call("db", "verify")
    assert "unhealthy" not in twins.call("db", "healthcheck")


def refused(twins: Desk, code: str) -> list[str]:
    """The dry run and the merge refuse for the same reason; the way out is returned."""
    preview = twins.read(*MERGE, "--dry-run")["preview"]
    assert preview["blocked"]
    answer = twins.call(*MERGE, "--confirm", fails=True)
    assert code in answer
    steps: list[str] = preview["clearance"]
    assert all(step in answer for step in steps)
    return steps


def pooled(twins: Desk) -> dict[str, Any]:
    reading: dict[str, Any] = twins.read("reports", "pool")["pooled"]["KEG"]
    return reading


def test_two_records_that_held_the_same_pooled_type_become_one(twins: Desk) -> None:
    twins.issue("4")
    twins.call("movements", "issue", *TWIN, "3", "--on", "2026-11-26", "--reference", "D2")
    twins.call("movements", "return", *TWIN, "3", "--on", "2026-11-28")
    before = pooled(twins)
    liability = twins.call("reports", "liability", "--as-of", "2026-11-30")
    merged(twins)
    assert pooled(twins) == before
    assert before["with_customers"] == 4
    assert twins.call("reports", "liability", "--as-of", "2026-11-30") == liability
    assert twins.read("parties", "show", "ACME")["holding"]["quantity"] == 4
    twins.call("movements", "return", *STOCK, "4", "--on", "2026-12-01")
    twins.call("db", "verify")


def test_the_dry_run_refuses_what_the_merge_refuses(twins: Desk) -> None:
    twins.call("movements", "issue", *TWIN, "3", "--on", "2026-11-26", "--reference", "D2")
    steps = refused(twins, "party.merge_has_balance")
    assert steps == ["movements return --party TWIN --type KEG --quantity 3"]
    twins.call(*steps[0].split())
    merged(twins)


def test_a_count_waiting_at_the_duplicate_is_cleared_first(twins: Desk) -> None:
    twins.issue("4")
    for party in ("ACME", "TWIN"):
        twins.call("counts", "open", "--at-party", party, "--type", "KEG", actor="Stock")
    steps = refused(twins, "party.merge_open_count")
    assert steps == ['counts cancel cnt-000002 --reason "merged into another record"']
    twins.call("counts", "cancel", "cnt-000002", "--reason", "merged into another record")
    merged(twins)


def test_the_surviving_record_keeps_its_own_agreed_price(twins: Desk) -> None:
    twins.call("types", "add", "CRATE", "Crate", "--tracking", "pooled", "--deposit", "5.00")
    for party, kind, price in (
        ("ACME", "KEG", "28.00"),
        ("TWIN", "KEG", "25.00"),
        ("TWIN", "CRATE", "4.00"),
    ):
        twins.call("parties", "rate", party, kind, "--deposit", price, "--from", "2026-12-20")
    merged(twins)
    assert "28.00" in twins.call("parties", "rates", "ACME", "--type", "KEG")
    assert "4.00" in twins.call("parties", "rates", "ACME", "--type", "CRATE")
    assert "25.00" in twins.call("parties", "rates", "TWIN", "--type", "KEG")


def test_a_customer_is_not_merged_into_a_carrier(twins: Desk) -> None:
    twins.call("parties", "add", "ROAD", "Road", "--role", "carrier")
    into = ("parties", "merge", "TWIN", "ROAD")
    assert "TWIN is a customer and ROAD is a carrier" in twins.call(*into, "--dry-run")
    assert "party.merge_roles_differ" in twins.call(*into, "--confirm", fails=True)


def close_pages(twins: Desk) -> None:
    for step in twins.read("parties", "show", "TWIN")["clearance"]:
        assert step.startswith("statements close")
        twins.call(*shlex.split(step))


def november(twins: Desk, party: str) -> dict[str, Any]:
    order = ("--json", "statements", "generate", "--party", party, *NOVEMBER)
    page: dict[str, Any] = json.loads(twins.call(*order))["statement"]
    return page


def test_both_statements_for_one_month_stay_valid(twins: Desk) -> None:
    twins.issue("4")
    twins.call("movements", "issue", *TWIN, "3", "--on", "2026-11-26", "--reference", "D2")
    first, second = november(twins, "ACME"), november(twins, "TWIN")
    assert (first["closing_value_cents"], second["closing_value_cents"]) == (12000, 9000)
    twins.call("movements", "return", *TWIN, "3", "--on", "2026-12-01")
    close_pages(twins)
    merged(twins)
    assert "statement.overlap" in twins.call(
        "statements", "generate", "--party", "ACME", *NOVEMBER, fails=True
    )
    assert twins.read("statements", "stale")["stale"] == []


def test_a_correction_replaces_both_statements_of_a_merged_customer(twins: Desk) -> None:
    twins.issue("4")
    twins.call("movements", "issue", *TWIN, "3", "--on", "2026-11-26", "--reference", "D2")
    pages = [november(twins, party)["id"] for party in ("ACME", "TWIN")]
    twins.call("movements", "return", *TWIN, "3", "--on", "2026-12-01")
    close_pages(twins)
    merged(twins)
    later = "2026-12-21"
    twins.call("movements", "return", *STOCK, "1", "--on", "2026-11-30", day=later)
    correct = ("statements", "supersede", pages[1], "--reason", "a return came in late")
    assert "180.00" in twins.call(*correct, "--preview", day=later)
    page = json.loads(twins.call("--json", *correct, day=later))["statement"]
    assert page["closing_value_cents"] == 18000
    corrections = twins.read("reports", "statement-superseded")
    assert corrections["difference_cents"] == 18000 - 12000 - 9000
    replaced = corrections["statements"]
    assert sorted(row["statement"] for row in replaced) == pages
    assert {row["replacement"] for row in replaced} == {page["id"]}
    twins.call("db", "verify", day=later)


def test_two_pages_for_the_same_days_are_still_found(twins: Desk) -> None:
    twins.issue("4")
    page = november(twins, "ACME")["id"]
    with closing(sqlite3.connect(twins.path)) as db, db:
        db.execute("CREATE TEMP TABLE copy AS SELECT * FROM statements WHERE id = ?", (page,))
        db.execute("UPDATE copy SET id = 'stm-000099'")
        db.execute("INSERT INTO statements SELECT * FROM copy")
        db.execute(
            "INSERT INTO statement_lines SELECT 'stm-000099', position, movement_id, occurred_on,"
            " kind, type_id, quantity, value_cents FROM statement_lines WHERE statement_id = ?",
            (page,),
        )
    found = twins.call("db", "verify", fails=True)
    assert f"{page} (2026-11-01..2026-11-30) overlaps stm-000099" in found


def test_stock_moved_from_the_duplicate_first_is_counted_once(twins: Desk) -> None:
    twins.call("movements", "issue", *TWIN, "4", "--on", "2026-11-26", "--reference", "D2")
    twins.call(
        *("movements", "transfer", "--from", "TWIN", "--to", "ACME", "--type", "KEG"),
        *("--quantity", "4", "--on", "2026-11-28"),
    )
    pages = [november(twins, party) for party in ("TWIN", "ACME")]
    assert [page["closing_value_cents"] for page in pages] == [0, 12000]
    close_pages(twins)
    merged(twins)
    twins.call("statements", "supersede", pages[0]["id"], "--reason", "one customer now", "--force")
    page = twins.read("statements", "list", "--party", "ACME")["statements"][0]
    assert (page["issued_value_cents"], page["refunded_value_cents"]) == (12000, 0)
    assert page["closing_value_cents"] == 12000
    twins.call("db", "verify")


def test_two_records_refunded_by_one_run_become_one(twins: Desk) -> None:
    for party, reference in (("ACME", "D1"), ("TWIN", "D2")):
        line = ("--party", party, "--type", "KEG", "--quantity", "1")
        twins.call("movements", "issue", *line, "--on", "2026-11-26", "--reference", reference)
        cash = ("parties", "settle", party, "--collected", "--amount", "30.00")
        twins.call(*cash, "--on", "2026-11-26", "--reference", f"R-{reference}")
        twins.call("movements", "return", *line, "--on", "2026-11-28")
    twins.call("parties", "pay-out")
    merged(twins)
    assert twins.read("parties", "show", "ACME")["cash"]["refunded_cents"] == 6000


def test_each_record_keeps_the_cap_it_was_given(twins: Desk) -> None:
    twins.call("parties", "limit", "ACME", "--deposit-limit", "500.00", day="2026-12-01")
    twins.call("parties", "limit", "TWIN", "--deposit-limit", "300.00", day="2026-12-02")
    merged(twins)
    assert twins.read("parties", "limits", "ACME")["limits"] == [
        {"effective_from": "2026-12-01", "limit": "500.00", "limit_cents": 50000, "note": None}
    ]
