"""A receipt that was taken back is not printed as if the money were still there."""

from __future__ import annotations

from tests import test_deposit_desk
from tests.test_deposit_desk import Desk

desk = test_deposit_desk.desk


def test_a_receipt_taken_back_is_not_printed(desk: Desk) -> None:
    desk.issue()
    desk.collect()
    receipt = desk.read("parties", "settlements", "ACME")["settlements"][0]["id"]
    page = desk.path.with_name("receipt.html")
    order = ("letters", "receipt", receipt, "--out", str(page))
    desk.call(*order)
    page.unlink()
    desk.call("parties", "reverse-settlement", receipt, "--reason", "cheque bounced")
    refused = desk.call(*order, fails=True)
    assert f"{receipt} was taken back by" in refused and not page.exists()
    step = refused.split("Use ")[1].split(".")[0]
    assert receipt in desk.call(*step.split())
