"""A docket put right counts once, with the figure that is right, in the month it belongs to."""

from __future__ import annotations

import pytest

from tests import test_deposit_desk
from tests.test_deposit_desk import NOVEMBER, STOCK, Desk

desk = test_deposit_desk.desk

IN_NOVEMBER = ("--since", "2026-11-01", "--until", "2026-11-30")
DECEMBER = ("--since", "2026-12-01", "--until", "2026-12-20")


def correct(desk: Desk, movement: str, quantity: str) -> None:
    desk.call("movements", "correct-quantity", movement, "--quantity", quantity, "--reason", "typo")


def test_a_docket_corrected_after_a_return(desk: Desk) -> None:
    docket = desk.issue("20")
    desk.call("movements", "return", *STOCK, "5", "--on", "2026-11-27")
    desk.call(
        *("movements", "correct-quantity", docket, "--quantity", "19", "--reason", "counted again"),
        *("--on", "2026-11-28"),
    )
    for report, rows in (("party-return-rate", "parties"), ("type-return-rate", "types")):
        row = desk.read("reports", report, *IN_NOVEMBER)[rows][0]
        assert (row["issued"], row["returned"]) == (19, 5), report
    assert (
        desk.read("reports", "collection-rate", *IN_NOVEMBER)["collection"]["charged_cents"]
        == 57000
    )
    page = desk.path.with_name("receipt.html")
    desk.call("letters", "intake-receipt", "--party", "ACME", *IN_NOVEMBER, "--out", str(page))
    receipt = page.read_text(encoding="utf-8")
    assert "150.00" in receipt and "180.00" not in receipt
    month = desk.read("reports", "party-months", *IN_NOVEMBER)["rows"][0]
    assert (month["issues"], month["quantity"], month["value_cents"]) == (1, 19, 57000)


@pytest.mark.parametrize(("was", "now", "difference"), [("10", "8", -6000), ("8", "7", -3000)])
def test_a_docket_of_a_closed_month_moves_the_next_one_by_the_difference(
    desk: Desk, was: str, now: str, difference: int
) -> None:
    docket = desk.issue(was)
    desk.call("periods", "close", *NOVEMBER)
    november = desk.call("reports", "collection-rate", *IN_NOVEMBER)
    correct(desk, docket, now)
    reading = desk.read("reports", "collection-rate", *DECEMBER)["collection"]
    assert (reading["charged_cents"], reading["parties_charged"]) == (difference, 0)
    assert "%" not in desk.call("reports", "collection-rate", *DECEMBER)
    summary = desk.read("reports", "deposit-summary", *DECEMBER)
    assert summary["summary"]["charged_cents"] == difference
    assert desk.call("reports", "collection-rate", *IN_NOVEMBER) == november
    both = desk.read("reports", "collection-rate", *IN_NOVEMBER[:2], *DECEMBER[2:])
    assert both["collection"]["charged_cents"] == int(now) * 3000


def test_a_correction_taken_back_counts_as_the_docket_again(desk: Desk) -> None:
    docket = desk.issue("20")
    desk.call("movements", "return", *STOCK, "5", "--on", "2026-11-27")
    correct(desk, docket, "19")
    correct(desk, docket, "20")
    reading = desk.read("reports", "collection-rate", *IN_NOVEMBER[:2], *DECEMBER[2:])
    assert reading["collection"]["charged_cents"] == 60000
    correct(desk, docket, "22")
    reading = desk.read("reports", "collection-rate", *IN_NOVEMBER[:2], *DECEMBER[2:])
    assert reading["collection"]["charged_cents"] == 66000
    desk.call("db", "verify")


def test_a_smaller_quantity_asks_neither_the_cap_nor_the_promises(desk: Desk) -> None:
    desk.call("parties", "add", "NORTH", "North Foods", day="2026-11-01")
    desk.call(
        *("reservations", "add", "NORTH", "KEG", "--quantity", "95", "--pickup", "2026-12-30"),
        day="2026-11-20",
    )
    docket = desk.read(
        *("movements", "issue", *STOCK, "10", "--on", "2026-11-25", "--over-promise", "agreed")
    )["movement"]["id"]
    desk.call("parties", "limit", "ACME", "--deposit-limit", "200.00", day="2026-11-25")
    correct(desk, docket, "8")
    assert desk.read("parties", "show", "ACME")["holding"]["quantity"] == 8
    larger = desk.read("movements", "list", "--party", "ACME")["movements"]
    last = next(row["id"] for row in larger if row["kind"] == "issue" and row["quantity"] == 8)
    more = ("movements", "correct-quantity", last, "--quantity", "9", "--reason", "typo")
    assert "party.limit_exceeded" in desk.call(*more, fails=True)


def test_every_report_on_issues_counts_a_corrected_docket_the_same_way(desk: Desk) -> None:
    docket = desk.issue("20")
    desk.call("movements", "return", *STOCK, "5", "--on", "2026-11-27")
    desk.call(
        *("movements", "correct-quantity", docket, "--quantity", "19", "--reason", "counted again"),
        *("--on", "2026-11-28"),
    )
    demand = desk.read("reports", "type-demand", *IN_NOVEMBER)["points"][0]
    assert (demand["issues"], demand["quantity"]) == (1, 19)
    size = desk.read("reports", "issue-size", *IN_NOVEMBER)["parties"][0]
    assert (size["issues"], size["quantity"]) == (1, 19)
    for report in ("damage-rate", "stock-turns"):
        assert desk.read("reports", report, *IN_NOVEMBER)["types"][0]["issued"] == 19, report


def test_the_demand_letter_asks_for_the_deposit_of_lost_stock(desk: Desk) -> None:
    desk.issue("6")
    desk.call("movements", "loss", *STOCK, "6", "--on", "2026-11-27")
    page = desk.path.with_name("demand.html")
    said = desk.call("letters", "demand", "--party", "ACME", "--out", str(page))
    letter = page.read_text(encoding="utf-8")
    assert "Nothing is outstanding" not in letter
    assert "No containers are still with you" in letter
    assert "180.00" in letter
    assert "180.00 to pay" in said
    desk.call("parties", "settle", "ACME", "--amount", "180.00", "--collected")
    desk.call("letters", "demand", "--party", "ACME", "--out", str(page))
    assert "Nothing is outstanding" in page.read_text(encoding="utf-8")
