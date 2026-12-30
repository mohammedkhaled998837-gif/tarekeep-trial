"""Container types nothing has moved in a long time."""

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
    """One type last moved in June, one moved this week."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, tracking in (
        ("KEG", "Steel keg", "pooled"),
        ("CRATE", "Bakery crate", "pooled"),
    ):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                tracking,
                "--deposit",
                "10.00",
                "--from",
                "2026-01-01",
            )
            == 0
        )
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run_at(
            db,
            "2026-06-01T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "KEG",
            "--quantity",
            "40",
            "--on",
            "2026-06-01",
        )
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "20", "--on", "2026-12-24")
        == 0
    )
    return db


def test_the_type_nobody_touched_is_listed_with_what_stands(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "quiet-stock") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["KEG"]
    assert reading["types"][0]["on_hand"] == 40
    assert reading["types"][0]["value_cents"] == 40000
    assert reading["types"][0]["last_moved"] == "2026-06-01"


def test_a_short_quiet_spell_is_left_alone(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "quiet-stock", "--over-days", "400") == 0
    assert "every type has moved" in capsys.readouterr().out


def test_stock_out_with_customers_counts_as_still_ours(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run_at(
            depot,
            "2026-06-02T09:00:00+00:00",
            "movements",
            "issue",
            "--type",
            "KEG",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-06-02",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "quiet-stock") == 0
    row = json.loads(capsys.readouterr().out)["types"][0]
    assert row["on_hand"] == 30
    assert row["out_with_parties"] == 10
    assert row["value_cents"] == 40000


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "quiet.csv"
    assert run(depot, "reports", "quiet-stock", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("KEG,")


def test_a_negative_floor_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "quiet-stock", "--over-days", "-1") != 0
    assert "cannot be negative" in capsys.readouterr().err
