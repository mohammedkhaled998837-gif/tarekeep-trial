"""The list a collector works through."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def run_at(db: Path, at: str, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", at, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    """One customer owing 50.00 and unpaid, one paid up to date."""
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
    assert run(db, "parties", "add", "OWES", "Owes Bakery", "--phone", "0100") == 0
    assert run(db, "parties", "add", "PAID", "Paid Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "OWES",
            "--quantity",
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "PAID",
            "--quantity",
            "4",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "PAID",
            "--amount",
            "20.00",
            "--collected",
            "--on",
            "2026-12-04",
        )
        == 0
    )
    return db


def test_the_unpaid_customer_is_first_with_the_gap(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "collection-run") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["OWES"]
    assert reading["parties"][0]["owed_cents"] == 5000
    assert reading["parties"][0]["gap_cents"] == 5000
    assert reading["parties"][0]["last_paid"] is None
    assert reading["parties"][0]["days_since"] == 10_000
    assert reading["gap_cents"] == 5000


def test_a_customer_who_paid_up_leaves_the_list(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "OWES",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "collection-run") == 0
    assert json.loads(capsys.readouterr().out)["parties"] == []


def test_a_floor_on_days_narrows_the_list(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "collection-run", "--over-days", "30") == 0
    parties = json.loads(capsys.readouterr().out)["parties"]
    # The unpaid customer has never paid, so no day floor hides them; the paid one has a gap
    # of zero and never appears at all.
    assert [row["party"] for row in parties] == ["OWES"]


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "run.csv"
    assert run(depot, "reports", "collection-run", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("OWES,")


def test_a_corrected_receipt_puts_the_customer_back_on_the_run(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Money taken back is not a payment, so the party is chased again."""
    assert run(depot, "--json", "parties", "settlements", "PAID") == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settlement, "--reason", "typed twice") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "collection-run") == 0
    reading = json.loads(capsys.readouterr().out)
    assert "PAID" in [row["party"] for row in reading["parties"]]
