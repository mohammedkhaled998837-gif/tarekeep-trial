"""The same movement file brought in twice books nothing twice."""

from __future__ import annotations

from tests import test_deposit_desk
from tests.test_deposit_desk import Desk

desk = test_deposit_desk.desk

FILE = """occurred_on,kind,type,quantity,party,reference
2026-11-03,intake,KEG,40,,
2026-11-04,issue,KEG,5,ACME,
2026-11-04,issue,KEG,5,ACME,
2026-11-05,return,KEG,2,ACME,
2026-11-06,issue,KEG,3,ACME,D7
"""


def test_a_file_imported_again_is_refused_row_by_row(desk: Desk) -> None:
    path = desk.path.with_name("november.csv")
    path.write_text(FILE, encoding="utf-8")
    order = ("ledger", "import-movements", str(path))
    assert "5" in desk.call(*order)
    before = desk.call("reports", "pool")
    for extra in ((), ("--dry-run",)):
        refused = desk.call(*order, *extra, fails=True)
        assert refused.count("already booked as") == 5
        assert "this issue of 5 on 2026-11-04 is already booked as" in refused
    assert desk.call("reports", "pool") == before
    desk.call(*order, "--allow-duplicate")
    assert desk.read("parties", "show", "ACME")["holding"]["quantity"] == 22
    desk.call("db", "verify")
