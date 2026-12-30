"""How much of each container type is out working."""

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
    """A hundred crates, ten out with a customer."""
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
    return db


def test_the_split_between_out_and_on_site_is_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "utilisation") == 0
    reading = json.loads(capsys.readouterr().out)
    row = reading["types"][0]
    assert row["type"] == "CRATE"
    assert row["out_with_parties"] == 10
    assert row["on_site"] == 90
    assert row["total"] == 100
    assert row["share_out"] == 0.1


def test_a_floor_narrows_the_list_to_the_underworked(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "utilisation", "--under", "50") == 0
    assert len(json.loads(capsys.readouterr().out)["types"]) == 1
    assert run(depot, "--json", "reports", "utilisation", "--under", "5") == 0
    assert json.loads(capsys.readouterr().out)["types"] == []


def test_the_pool_total_is_read_across_types(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "utilisation") == 0
    assert "10 of 100 container(s) out working" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "utilisation.csv"
    assert run(depot, "reports", "utilisation", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("CRATE,")


def test_a_percentage_outside_the_scale_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "utilisation", "--under", "140") != 0
    assert "between 0 and 100" in capsys.readouterr().err
