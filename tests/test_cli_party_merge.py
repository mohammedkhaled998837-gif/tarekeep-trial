"""Folding a duplicate customer into the record that survives."""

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
    """Two records for one bakery, one crate type, stock on site."""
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
    assert run(db, "parties", "add", "HSN", "Hassan Bakery") == 0
    assert run(db, "parties", "add", "HASSAN", "Hassan Bakery (typo)") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-20")
        == 0
    )
    return db


def test_a_merge_moves_history_onto_the_surviving_record(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "movements", "issue", "--party", "HASSAN", "--type", "CRATE", "--quantity", "10")
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot, "movements", "return", "--party", "HASSAN", "--type", "CRATE", "--quantity", "10"
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "parties", "merge", "HASSAN", "HSN", "--confirm") == 0
    assert "HASSAN merged into HSN" in capsys.readouterr().out
    assert run(depot, "--json", "movements", "list", "--party", "HSN") == 0
    rows = json.loads(capsys.readouterr().out)["movements"]
    assert sorted(row["kind"] for row in rows) == ["issue", "return"]
    assert run(depot, "--json", "parties", "show", "HSN") == 0
    hsn_id = json.loads(capsys.readouterr().out)["party"]["id"]
    assert {row["to_party_id"] for row in rows if row["kind"] == "issue"} == {hsn_id}
    assert {row["from_party_id"] for row in rows if row["kind"] == "return"} == {hsn_id}
    assert run(depot, "--json", "movements", "list", "--party", "HASSAN") == 0
    assert json.loads(capsys.readouterr().out)["movements"] == []


def test_the_source_is_left_inactive_so_old_paperwork_still_resolves(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "merge", "HASSAN", "HSN", "--confirm") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "show", "HASSAN") == 0
    assert json.loads(capsys.readouterr().out)["party"]["active"] is False
    assert run(depot, "--json", "parties", "list") == 0
    listed = [row["code"] for row in json.loads(capsys.readouterr().out)["parties"]]
    assert listed == ["HSN"]


def test_a_party_that_still_holds_containers_is_not_merged(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "movements", "issue", "--party", "HASSAN", "--type", "CRATE", "--quantity", "4")
        == 0
    )
    capsys.readouterr()
    assert run(depot, "parties", "merge", "HASSAN", "HSN", "--confirm") != 0
    assert "still has 4 container(s) out, 4 pooled" in capsys.readouterr().err
    assert run(depot, "--json", "parties", "show", "HASSAN") == 0
    assert json.loads(capsys.readouterr().out)["party"]["active"] is True


def test_a_merge_needs_confirming(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "merge", "HASSAN", "HSN") != 0
    assert "--confirm" in capsys.readouterr().err


def test_a_party_cannot_be_merged_into_itself(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "merge", "HSN", "HSN", "--confirm") != 0
    assert "into itself" in capsys.readouterr().err


def test_a_closed_party_cannot_be_the_one_that_survives(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "deactivate", "HSN") == 0
    capsys.readouterr()
    assert run(depot, "parties", "merge", "HASSAN", "HSN", "--confirm") != 0
    assert "not active" in capsys.readouterr().err


def test_a_dry_run_counts_what_would_move(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "movements", "issue", "--party", "HASSAN", "--type", "CRATE", "--quantity", "10")
        == 0
    )
    assert (
        run(
            depot, "movements", "return", "--party", "HASSAN", "--type", "CRATE", "--quantity", "10"
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "parties", "merge", "HASSAN", "HSN", "--dry-run") == 0
    preview = json.loads(capsys.readouterr().out)["preview"]
    moves = {row["what"]: row["rows"] for row in preview["moves"]}
    assert moves["movements.to_party_id"] == 1
    assert moves["movements.from_party_id"] == 1
    assert preview["blocked"] is None
    assert run(depot, "--json", "parties", "show", "HASSAN") == 0
    assert json.loads(capsys.readouterr().out)["party"]["active"] is True


def test_a_dry_run_says_why_the_merge_would_be_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "movements", "issue", "--party", "HASSAN", "--type", "CRATE", "--quantity", "4")
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "parties", "merge", "HASSAN", "HSN", "--dry-run") == 0
    preview = json.loads(capsys.readouterr().out)["preview"]
    assert preview["blocked"] == "party HASSAN still has 4 container(s) out"
