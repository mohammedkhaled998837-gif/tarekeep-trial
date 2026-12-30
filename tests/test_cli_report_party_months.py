"""What each customer was charged in deposit, month by month."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One customer charged in November and less in December, one charged only once."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "CRATE",
            "Bakery crate",
            "--tracking",
            "pooled",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "NILE", "Nile Cafe") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "200", "--on", "2026-10-01")
        == 0
    )
    for party, quantity, on in (
        ("GOOD", "20", "2026-11-04"),
        ("GOOD", "8", "2026-12-06"),
        ("NILE", "4", "2026-12-09"),
    ):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                party,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                on,
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_each_month_is_valued_at_the_deposit_it_charged(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-months",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    charged = {(row["month"], row["party"]): row["value_cents"] for row in reading["rows"]}
    assert charged[("2026-11", "GOOD")] == 10_000
    assert charged[("2026-12", "GOOD")] == 4_000
    assert charged[("2026-12", "NILE")] == 2_000
    assert reading["charged_cents"] == 16_000


def test_the_months_are_totalled_and_the_biggest_fall_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "party-months", "--since", "2026-11-01", "--until", "2026-12-31") == 0
    )
    out = capsys.readouterr().out
    assert "2026-12  60.00 charged" in out
    assert "2026-11  100.00 charged" in out
    assert "biggest fall: GOOD (Good Bakery) from 100.00 to 40.00" in out


def test_one_customer_can_be_read_on_its_own(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-months",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
            "--party",
            "NILE",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["rows"]] == ["NILE"]


def test_a_backwards_stretch_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "party-months", "--since", "2026-12-31", "--until", "2026-11-01") == 2
    )
    assert "since is after until" in capsys.readouterr().err


def test_the_rows_can_be_written_to_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "party-months.csv"
    assert (
        run(
            depot,
            "reports",
            "party-months",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
            "--out",
            str(target),
        )
        == 0
    )
    body = target.read_text(encoding="utf-8")
    assert "month,party,name,issues,containers,charged_cents" in body
    assert "2026-12,GOOD,Good Bakery" in body


def test_the_money_that_came_in_is_beside_the_money_charged(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A month's charge and the money that answered it are the tab, not the turnover."""
    assert (
        run(
            depot,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "60.00",
            "--collected",
            "--on",
            "2026-11-20",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-months",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    charged = {(row["month"], row["party"]): row for row in reading["rows"]}
    assert charged[("2026-11", "GOOD")]["collected_cents"] == 6_000
    assert charged[("2026-11", "GOOD")]["unpaid_cents"] == 4_000
    assert charged[("2026-12", "GOOD")]["unpaid_cents"] == 4_000
    target = tmp_path / "tab.csv"
    assert (
        run(
            depot,
            "reports",
            "party-months",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
            "--out",
            str(target),
        )
        == 0
    )
    assert "collected_cents,unpaid_cents" in target.read_text(encoding="utf-8")
    assert "biggest tab: GOOD (Good Bakery) owes 40.00" in capsys.readouterr().out


def test_a_corrected_receipt_leaves_the_month_unpaid(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Money that was corrected away is not the month's answer to the charge."""
    assert (
        run(
            depot,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "40.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "GOOD") == 0
    receipts = json.loads(capsys.readouterr().out)["settlements"]
    wrong = next(row for row in receipts if row["amount_cents"] == 4000)
    assert run(depot, "parties", "reverse-settlement", wrong["id"], "--reason", "wrong month") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-months",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    rows = {
        (row["month"], row["party"]): row for row in json.loads(capsys.readouterr().out)["rows"]
    }
    assert rows[("2026-12", "GOOD")]["collected_cents"] == 0
    assert rows[("2026-12", "GOOD")]["unpaid_cents"] == 4_000
