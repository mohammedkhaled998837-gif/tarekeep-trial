"""Which customers a period's statements never reached."""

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
def depot(tmp_path: Path) -> Path:
    """Two customers traded in December; only one statement was issued."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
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
            "ACME",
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
            "NILE",
            "--quantity",
            "5",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    return db


def test_the_customer_without_a_statement_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-coverage",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["NILE"]
    assert reading["parties"][0]["quantity"] == 5


def test_a_period_everyone_has_is_quiet(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "statement-coverage", "--from", "2026-11-01", "--to", "2026-11-30")
        == 0
    )
    assert "every customer who traded" in capsys.readouterr().out


def test_a_wider_period_is_not_covered_by_a_narrower_statement(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-coverage",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["ACME", "NILE"]


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "coverage.csv"
    assert (
        run(
            depot,
            "reports",
            "statement-coverage",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("NILE,")


def test_the_period_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "statement-coverage", "--from", "2026-12-20", "--to", "2026-12-01")
        != 0
    )
    assert "from is after to" in capsys.readouterr().err
