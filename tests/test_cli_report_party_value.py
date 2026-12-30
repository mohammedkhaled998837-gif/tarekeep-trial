"""What each customer has been worth, read as a whole."""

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
    """Two customers: one busy with money in, one quiet."""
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
            "20",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "80.00",
            "--collected",
            "--on",
            "2026-12-05",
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
    return db


def test_the_busiest_customer_comes_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "party-value") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["ACME", "NILE"]
    assert reading["parties"][0]["containers_handled"] == 20
    assert reading["parties"][0]["collected_cents"] == 8000
    assert reading["parties"][0]["net_cents"] == 8000
    assert reading["parties"][0]["first_seen"] == "2026-12-02"


def test_a_customer_with_nothing_moved_is_left_out(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "IDLE", "Idle Ltd") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "party-value") == 0
    parties = [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]]
    assert "IDLE" not in parties


def test_the_list_stops_at_the_limit(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "party-value", "--limit", "1") == 0
    assert len(json.loads(capsys.readouterr().out)["parties"]) == 1


def test_a_floor_on_movements_narrows_the_list(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "party-value", "--min-movements", "2") == 0
    assert json.loads(capsys.readouterr().out)["parties"] == []


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "value.csv"
    assert run(depot, "reports", "party-value", "--out", str(target)) == 0
    assert "wrote 2 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("ACME,")


def test_a_negative_limit_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "party-value", "--limit", "-1") != 0
    assert "cannot be negative" in capsys.readouterr().err


def test_a_reversed_movement_is_not_counted_twice(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A movement that was undone is history, and its reversal is the correction."""
    assert run(depot, "--json", "movements", "list") == 0
    rows = json.loads(capsys.readouterr().out)["movements"]
    issued = next(row["id"] for row in rows if row["kind"] == "issue" and row["quantity"] == 20)
    assert run(depot, "movements", "reverse", issued, "--reason", "typed twice") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "party-value") == 0
    reading = json.loads(capsys.readouterr().out)
    assert "ACME" not in [row["party"] for row in reading["parties"]]
