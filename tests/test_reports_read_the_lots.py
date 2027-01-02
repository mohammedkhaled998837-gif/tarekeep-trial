"""Reports about what is out read each lot as it stood, however late its paper came in."""

from __future__ import annotations

from tests import test_deposit_desk
from tests.test_deposit_desk import STOCK, Desk

desk = test_deposit_desk.desk


def test_a_return_entered_late_counts_once_in_the_value_trend(desk: Desk) -> None:
    desk.issue()
    desk.call("movements", "return", *STOCK, "8", "--on", "2026-12-05", day="2026-12-05")
    desk.call("movements", "return", *STOCK, "2", "--on", "2026-11-28", day="2026-12-06")
    points = desk.read("reports", "value-trend", "--months", "2")["points"]
    november = next(point for point in points if point["on"] == "2026-11-30")
    assert (november["quantity"], november["value_cents"]) == (8, 24000)
    liability = desk.call("reports", "liability", "--as-of", "2026-11-30")
    assert "240.00" in liability


def test_a_corrected_or_cancelled_issue_is_no_turnaround(desk: Desk) -> None:
    period = ("reports", "turn-time", "--since", "2026-11-01", "--until", "2026-12-20")
    wrong = desk.issue()
    desk.call("movements", "correct-quantity", wrong, "--quantity", "8", "--reason", "typed 10")
    cancelled = desk.read("movements", "issue", *STOCK, "3", "--on", "2026-11-26")
    desk.call("movements", "reverse", cancelled["movement"]["id"], "--reason", "other customer")
    row = desk.read(*period)["types"][0]
    assert (row["returned"], row["still_out"], row["oldest_days"]) == (0, 1, 25)
    desk.call("movements", "return", *STOCK, "8", "--on", "2026-12-05")
    row = desk.read(*period)["types"][0]
    assert (row["returned"], row["average_days"], row["still_out"]) == (1, 10, 0)


def test_a_lost_cylinder_is_not_out_with_anybody(desk: Desk) -> None:
    desk.call("types", "add", "CYL", "Cylinder", "--deposit", "50.00", "--from", "2026-01-01")
    line = ("--party", "ACME", "--type", "CYL")
    for serial in ("C-1", "C-2"):
        desk.call("containers", "register", serial, "--type", "CYL")
    desk.call("movements", "issue", *line, "--serial", "C-1", "--serial", "C-2")
    desk.call("movements", "loss", *line, "--serial", "C-1")
    reading = desk.read("reports", "serial-holders")
    assert (reading["serials"], reading["value_cents"]) == (1, 5000)
    desk.call("movements", "loss", *line, "--serial", "C-2")
    assert desk.read("reports", "serial-holders")["serials"] == 0


def test_lots_at_different_prices_keep_their_own(desk: Desk) -> None:
    desk.issue("4")
    desk.call("types", "rate", "KEG", "--deposit", "35.00", "--from", "2026-12-01")
    desk.call("movements", "issue", *STOCK, "2", "--on", "2026-12-02", "--reference", "D2")
    reading = desk.read("reports", "rate-missing")
    assert reading["value_cents"] == 4 * 3000 + 2 * 3500
    rows = [(row["quantity"], row["list_cents"]) for row in reading["holdings"]]
    assert rows == [(4, 3000), (2, 3500)]
