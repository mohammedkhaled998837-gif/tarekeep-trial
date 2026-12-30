"""How much of each type comes back after it goes out."""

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
    """Crates come back in full, trays come back half."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name in (("CRATE", "Bakery crate"), ("TRAY", "Bakery tray")):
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
                "5.00",
                "--from",
                "2026-01-01",
            )
            == 0
        )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    for code, quantity in (("CRATE", "100"), ("TRAY", "100")):
        assert (
            run(
                db,
                "movements",
                "intake",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                "2026-12-01",
            )
            == 0
        )
    for code, issued, returned in (("CRATE", "10", "10"), ("TRAY", "20", "10")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                "GOOD",
                "--type",
                code,
                "--quantity",
                issued,
                "--on",
                "2026-12-02",
            )
            == 0
        )
        assert (
            run(
                db,
                "movements",
                "return",
                "--party",
                "GOOD",
                "--type",
                code,
                "--quantity",
                returned,
                "--on",
                "2026-12-10",
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_weakest_type_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "type-return-rate", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert reading["weakest_rate"] == 50.0
    assert reading["types"][0]["type"] == "TRAY"
    assert reading["types"][1]["rate"] == 100.0


def test_a_stretch_with_no_issue_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "type-return-rate",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    assert "nothing was issued" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "types.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "type-return-rate",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
