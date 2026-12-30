"""Where each customer's paperwork stands."""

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
    """Two customers with December statements; one of them was handed over."""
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
            "4",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert run(db, "statements", "generate-all", "--from", "2026-12-01", "--to", "2026-12-20") == 0
    return db


def statement_id(db: Path, capsys: pytest.CaptureFixture[str]) -> str:
    assert run(db, "--json", "statements", "list", "--party", "ACME") == 0
    return str(json.loads(capsys.readouterr().out)["statements"][0]["id"])


def test_each_customer_reads_with_its_paperwork_state(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement = statement_id(depot, capsys)
    assert (
        run(depot, "statements", "deliver", statement, "--method", "handed", "--on", "2026-12-22")
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "statement-queue") == 0
    rows = json.loads(capsys.readouterr().out)["parties"]
    by_party = {row["party"]: row for row in rows}
    assert by_party["ACME"]["delivered"] is True
    assert by_party["ACME"]["days_waiting"] == 0
    assert by_party["NILE"]["delivered"] is False
    assert by_party["NILE"]["days_waiting"] == 0
    assert by_party["NILE"]["last_period_end"] == "2026-12-20"


def test_the_waiting_only_list_hides_the_done_ones(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement = statement_id(depot, capsys)
    assert (
        run(depot, "statements", "deliver", statement, "--method", "handed", "--on", "2026-12-22")
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "statement-queue", "--waiting-only") == 0
    rows = json.loads(capsys.readouterr().out)["parties"]
    assert [row["party"] for row in rows] == ["NILE"]


def test_a_customer_with_no_movements_is_left_out(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(depot, "parties", "add", "IDLE", "Idle Ltd") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "statement-queue") == 0
    rows = [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]]
    assert "IDLE" not in rows


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    capsys.readouterr()
    target = tmp_path / "queue.csv"
    assert run(depot, "reports", "statement-queue", "--out", str(target)) == 0
    assert "wrote 2 row(s)" in capsys.readouterr().out
    assert "ACME" in target.read_text(encoding="utf-8")
