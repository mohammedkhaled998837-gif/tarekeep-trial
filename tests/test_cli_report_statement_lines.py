"""What the issued statements charged, read by container type."""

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
    """Two types issued to one customer, with a December statement covering both."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, deposit in (("CRATE", "Bakery crate", "5.00"), ("KEG", "Steel keg", "40.00")):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                "pooled",
                "--deposit",
                deposit,
                "--from",
                "2026-01-01",
            )
            == 0
        )
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "KEG", "--quantity", "20", "--on", "2026-12-01")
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
            "KEG",
            "--party",
            "ACME",
            "--quantity",
            "2",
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


def test_the_lines_are_grouped_by_type_biggest_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-lines",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["KEG", "CRATE"]
    keg = reading["types"][0]
    assert keg["quantity"] == 2
    assert keg["value_cents"] == 8000
    assert keg["parties"] == 1


def test_a_period_with_no_statement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "statement-lines", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    )
    assert "no statement covers" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "lines.csv"
    assert (
        run(
            depot,
            "reports",
            "statement-lines",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 2 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("KEG,")


def test_the_period_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "statement-lines", "--from", "2026-12-20", "--to", "2026-12-01") != 0
    )
    assert "from is after to" in capsys.readouterr().err
