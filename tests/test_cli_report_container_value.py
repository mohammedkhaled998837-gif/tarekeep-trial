"""What the pool is worth, yard against street."""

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
    """A hundred crates at 5.00, ten of them out with a customer."""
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


def test_the_value_is_split_between_out_and_on_site(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "container-value") == 0
    reading = json.loads(capsys.readouterr().out)
    row = reading["types"][0]
    assert row["rate_cents"] == 500
    assert row["out_with_parties"] == 10
    assert row["out_value_cents"] == 5000
    assert row["on_site"] == 90
    assert row["site_value_cents"] == 45000
    assert row["total_value_cents"] == 50000
    assert reading["total_value_cents"] == 50000


def test_a_retired_type_leaves_the_page(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "types",
            "add",
            "OLD",
            "Old crate",
            "--tracking",
            "pooled",
            "--deposit",
            "1.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(depot, "types", "retire", "OLD") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "container-value") == 0
    codes = [row["type"] for row in json.loads(capsys.readouterr().out)["types"]]
    assert codes == ["CRATE"]


def test_the_page_says_both_sides(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "container-value") == 0
    assert "50.00 out with customers, 450.00 in the yard" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "value.csv"
    assert run(depot, "reports", "container-value", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("CRATE,")


def test_a_past_day_reads_the_pool_it_had(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The value is read on the day asked for, not from the containers standing today."""
    assert run(depot, "--json", "reports", "container-value", "--as-of", "2026-11-30") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["as_of"] == "2026-11-30"
    assert reading["count"] == 0
    assert reading["total_value_cents"] == 0
