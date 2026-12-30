"""The depot read one label at a time."""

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
    """Two labelled customers with stock out and cash on the books."""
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
    assert run(db, "parties", "tag", "ACME", "wholesale") == 0
    assert run(db, "parties", "tag", "NILE", "retail") == 0
    return db


def test_each_label_is_read_with_what_it_carries(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "tag-summary") == 0
    reading = json.loads(capsys.readouterr().out)
    by_tag = {row["tag"]: row for row in reading["tags"]}
    assert by_tag["wholesale"]["parties"] == 1
    assert by_tag["wholesale"]["containers_out"] == 10
    assert by_tag["wholesale"]["value_cents"] == 5000
    assert by_tag["wholesale"]["cash_cents"] == 8000
    assert by_tag["wholesale"]["gap_cents"] == 3000
    assert by_tag["retail"]["value_cents"] == 2000


def test_one_label_can_be_read_alone(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "tag-summary", "--tag", "retail") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["tag"] for row in reading["tags"]] == ["retail"]


def test_an_unused_label_reads_as_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "tag-summary", "--tag", "ghost") == 0
    row = json.loads(capsys.readouterr().out)["tags"][0]
    assert row["parties"] == 0
    assert row["value_cents"] == 0


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "tags.csv"
    assert run(depot, "reports", "tag-summary", "--out", str(target)) == 0
    assert "wrote 2 row(s)" in capsys.readouterr().out
    assert "wholesale" in target.read_text(encoding="utf-8")
