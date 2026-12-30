"""How much of what a customer takes actually comes back."""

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
    """One bakery brings everything back, one brings half."""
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
    for code, issued, returned in (("GOOD", "10", "10"), ("SPOT", "20", "10")):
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
                code,
                "--type",
                "CRATE",
                "--quantity",
                returned,
                "--on",
                "2026-12-10",
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_weakest_customer_is_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "party-return-rate", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert reading["weakest_rate"] == 50.0
    assert reading["parties"][0]["party"] == "SPOT"
    assert reading["parties"][0]["kept"] == 10
    assert reading["parties"][1]["rate"] == 100.0


def test_a_stretch_with_no_issue_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "party-return-rate",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    assert "nobody was issued stock" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "rates.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-return-rate",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
