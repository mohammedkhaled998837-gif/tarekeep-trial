"""A count that is not worth posting can be given up at any point before it is posted."""

from __future__ import annotations

from tests import test_deposit_desk
from tests.test_deposit_desk import Desk

desk = test_deposit_desk.desk

OPEN_COUNT = ("counts", "open", "--at-party", "ACME", "--type", "KEG")


def test_an_open_count_is_cancelled_by_a_second_signer(desk: Desk) -> None:
    desk.issue()
    session = desk.call(*OPEN_COUNT, actor="Stock").split()[1]
    cancel = ("counts", "cancel", session, "--reason", "opened for the wrong customer")
    assert f"another actor must cancel count {session}" in desk.call(
        *cancel, actor="Stock", fails=True
    )
    assert "cancelled" in desk.call(*cancel)
    assert desk.read("reports", "unposted-counts")["count"] == 0
    assert "cannot be cancelled" in desk.call(*cancel, fails=True)
    desk.call(*OPEN_COUNT, actor="Stock")
    desk.call("db", "verify")


def test_a_posted_count_cannot_be_given_up(desk: Desk) -> None:
    desk.issue()
    session = desk.count("10")
    desk.call("counts", "post", session)
    refused = desk.call("counts", "cancel", session, "--reason", "stock changed", fails=True)
    assert f"count {session} is posted, so it cannot be cancelled" in refused
