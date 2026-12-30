"""The covering note for a run of demand letters."""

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
    """Two customers holding crates, one of them holding twice as many."""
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
    for code, name in (("GOOD", "Good Bakery"), ("SPOT", "Corner Shop")):
        assert run(db, "parties", "add", code, name) == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    for code, quantity in (("GOOD", "10"), ("SPOT", "4")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                code,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                "2026-12-02",
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_run_totals_what_it_asks_for(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "run.html"
    assert run(depot, "--json", "letters", "demand-run", "--out", str(target)) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["letters"] == 2
    assert reading["containers"] == 14
    assert reading["value_cents"] == 7000
    assert reading["parties"][0]["party"] == "GOOD"
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "70.00" in page


def test_a_book_with_nothing_out_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "early.html"
    assert (
        run(depot, "--json", "letters", "demand-run", "--on", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["letters"] == 0
    assert "nothing to demand" in target.read_text(encoding="utf-8")


def test_a_run_dated_before_a_return_still_asks_for_the_stock(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The note counts the letters that went out on its day."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "SPOT",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "run.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "demand-run",
            "--on",
            "2026-12-10",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["letters"] == 2
    assert reading["containers"] == 14
    assert reading["value_cents"] == 7000
