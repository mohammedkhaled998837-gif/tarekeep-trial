"""A return that comes in after a later one is refused with the truth and a way out."""

from __future__ import annotations

from tests import test_deposit_desk
from tests.test_deposit_desk import STOCK, Desk

desk = test_deposit_desk.desk


def test_a_late_return_says_what_is_held_and_which_day_fits(desk: Desk) -> None:
    desk.call("movements", "issue", *STOCK, "5", "--on", "2026-11-01", "--reference", "D1")
    desk.call("movements", "issue", *STOCK, "5", "--on", "2026-11-20", "--reference", "D2")
    desk.call("movements", "return", *STOCK, "3", "--on", "2026-11-25")
    late = ("movements", "return", *STOCK, "4", "--note", "paper of 10 November")
    refused = desk.call(*late, "--on", "2026-11-10", fails=True)
    assert "the party holds 7 of that type, but only 2 of them went out by 2026-11-10" in refused
    day = refused.split("Use --on ")[1].split()[0]
    assert day == "2026-11-20"
    desk.call(*late, "--on", day)
    assert desk.read("parties", "show", "ACME")["holding"]["quantity"] == 3
    desk.call("db", "verify")
