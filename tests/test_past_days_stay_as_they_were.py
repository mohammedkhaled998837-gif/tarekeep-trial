"""A customer switched off or a type retired later doesn't change what a past day says."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests import test_deposit_desk
from tests.test_deposit_desk import NOVEMBER, STOCK, Desk

desk = test_deposit_desk.desk

AS_OF = ("--as-of", "2026-11-30")
LABEL = ("--tag", "wholesale")
SUMMARY = ("reports", "summary", *NOVEMBER)


@pytest.fixture
def november(desk: Desk) -> Desk:
    """Six kegs out in a November that is closed, and all of them back in December."""
    desk.call("parties", "tag", "ACME", "wholesale", day="2026-11-02")
    desk.call("parties", "limit", "ACME", "--deposit-limit", "500.00", day="2026-11-02")
    desk.issue("6")
    desk.call("periods", "close", *NOVEMBER)
    desk.call("movements", "return", *STOCK, "6", "--on", "2026-12-03")
    return desk


def test_a_closed_month_keeps_the_money_of_a_customer_switched_off(november: Desk) -> None:
    before = november.call(*SUMMARY)
    assert "closing     180.00" in before and "moved       180.00" in before
    december = ("reports", "summary", "--from", "2026-12-01", "--to", "2026-12-31")
    opened = november.call(*december, day="2026-12-31")
    assert "opening     180.00" in opened and "closing     0.00" in opened
    november.call("parties", "deactivate", "ACME")
    assert november.call(*SUMMARY) == before
    assert november.call(*december, day="2026-12-31") == opened


@pytest.mark.parametrize(
    "report",
    [
        ("liability", *AS_OF),
        ("liability", *AS_OF, *LABEL),
        ("exposure", *AS_OF),
        ("exposure", *AS_OF, *LABEL),
        ("revaluation", "KEG", "--rate", "35.00", *AS_OF),
        ("headroom", *AS_OF),
        ("headroom", *AS_OF, *LABEL),
        ("statement-coverage", *NOVEMBER),
    ],
    ids=" ".join,
)
def test_a_past_day_still_names_a_customer_switched_off(
    november: Desk, report: tuple[str, ...]
) -> None:
    before = november.call("reports", *report)
    assert "ACME" in before
    november.call("parties", "deactivate", "ACME")
    assert november.call("reports", *report) == before


def test_a_label_narrows_the_exposure_of_a_past_day(november: Desk) -> None:
    november.call("parties", "untag", "ACME", "wholesale")
    shown = november.call("reports", "exposure", *AS_OF, *LABEL)
    assert "nothing was out on 2026-11-30" in shown


def test_today_leaves_out_an_account_switched_off(november: Desk) -> None:
    november.call("parties", "deactivate", "ACME")
    assert "no party carries a cap" in november.call("reports", "headroom")


def test_the_lines_of_a_labelled_customer_are_exported_after_the_switch(
    november: Desk, tmp_path: Path
) -> None:
    target = str(tmp_path / "lines.csv")
    export = ("statements", "export", *NOVEMBER, "--out", target, *LABEL)
    november.call("statements", "generate", "--party", "ACME", *NOVEMBER)
    assert "wrote 1 line(s)" in november.call(*export)
    november.call("statements", "close", "stm-000001", "--reason", "settled")
    november.call("parties", "deactivate", "ACME")
    assert "wrote 1 line(s)" in november.call(*export)


@pytest.mark.parametrize(
    "report",
    [
        ("container-value", *AS_OF),
        ("stock-turns", "--since", "2026-11-01", "--until", "2026-11-30"),
        ("count-coverage", *AS_OF),
        ("coverage", *AS_OF),
        ("liability", *AS_OF),
    ],
    ids=" ".join,
)
def test_a_past_day_still_counts_a_type_retired_later(
    november: Desk, report: tuple[str, ...]
) -> None:
    before = november.call("reports", *report)
    november.call("types", "retire", "KEG")
    assert november.call("reports", *report) == before


def test_what_a_retired_type_left_in_the_yard_is_still_in_the_pool(november: Desk) -> None:
    valued = november.call("reports", "container-value")
    assert "3000.00 in the yard" in valued
    pool = november.read("reports", "pool")["pooled"]
    november.call("types", "retire", "KEG")
    assert november.call("reports", "container-value") == valued
    assert november.read("reports", "pool")["pooled"] == pool
    assert "KEG" not in november.call("reports", "count-coverage")


def test_a_printed_statement_names_a_retired_type(november: Desk, tmp_path: Path) -> None:
    page = tmp_path / "page.html"
    november.call("statements", "generate", "--party", "ACME", *NOVEMBER)
    november.call("types", "retire", "KEG")
    november.call("statements", "render", "stm-000001", "--out", str(page))
    assert "<td>KEG</td>" in page.read_text(encoding="utf-8")
