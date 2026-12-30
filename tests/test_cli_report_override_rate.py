"""How often a customer's deposit cap is let past."""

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
    """One customer whose second issue was let past a cap, one within it."""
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
    assert run(db, "parties", "add", "CAPPED", "Capped Bakery") == 0
    assert run(db, "parties", "add", "FREE", "Free Bakery") == 0
    assert run(db, "parties", "limit", "CAPPED", "--deposit-limit", "20.00") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "CAPPED",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "CAPPED",
            "--type",
            "CRATE",
            "--quantity",
            "8",
            "--on",
            "2026-12-03",
            "--over-cap",
            "order already loaded",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "FREE",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-04",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_overridden_customer_is_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "override-rate", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["CAPPED", "FREE"]
    assert reading["parties"][0]["overrides"] == 1
    assert reading["parties"][0]["percent"] == 50.0
    assert reading["parties"][1]["percent"] == 0.0
    assert reading["overrides"] == 1


def test_a_stretch_with_no_issue_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "override-rate", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "nothing was issued" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "overrides.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "override-rate",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
