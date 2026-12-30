"""Ledger commands: backup, restore, import and the statement correction path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, *args])


@pytest.fixture
def ready(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger.sqlite"
    assert run(ledger, "actors", "add", SIGNER, "--role", "supervisor") == 0
    return ledger


def write_csv(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _seed_types(ledger: Path) -> None:
    """A serial keg and a pooled pallet, both priced from the first of January."""
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "types",
            "add",
            "KEG50",
            "Keg",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "types",
            "add",
            "PAL",
            "Pallet",
            "--deposit",
            "5.00",
            "--tracking",
            "pooled",
            "--from",
            "2026-01-01",
        )
        == 0
    )


def _seed_party_and_container(ledger: Path) -> None:
    """One customer, and one registered keg."""
    assert (
        run(ledger, "--actor", SIGNER, "parties", "add", "ACME", "Acme", "--role", "customer") == 0
    )
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "containers",
            "register",
            "K-1",
            "--type",
            "KEG50",
            "--acquired",
            "2026-01-01",
        )
        == 0
    )


def _seed_stock_moves(ledger: Path) -> None:
    """Two pallets in, and the keg issued to the customer."""
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "intake",
            "--type",
            "PAL",
            "--quantity",
            "2",
            "--on",
            "2026-01-03",
        )
        == 0
    )
    assert (
        run(
            ledger,
            "--actor",
            SIGNER,
            "movements",
            "issue",
            "--type",
            "KEG50",
            "--party",
            "ACME",
            "--serial",
            "K-1",
            "--on",
            "2026-01-05",
        )
        == 0
    )


def _seed_one_issue(ledger: Path) -> None:
    """A pallet taken in, and a keg registered and issued to one customer."""
    _seed_types(ledger)
    _seed_party_and_container(ledger)
    _seed_stock_moves(ledger)


def test_restore_materialises_a_second_ledger(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    backup_path = tmp_path / "monday.sqlite"
    assert run(ready, "ledger", "backup", str(backup_path)) == 0
    capsys.readouterr()
    restored = tmp_path / "tuesday.sqlite"
    assert run(ready, "ledger", "restore", str(backup_path), str(restored)) == 0
    assert "restored" in capsys.readouterr().out
    assert restored.exists()
    assert run(restored, "actors", "list") == 0
    assert SIGNER in capsys.readouterr().out


def test_backup_json_payload(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    backup_path = tmp_path / "monday.sqlite"
    assert run(ready, "--json", "ledger", "backup", str(backup_path)) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["backup"]["integrity"] == "ok"
    assert payload["backup"]["schema_version"] >= 1


def test_statement_supersede_command(ready: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(ready, "--actor", SIGNER, "parties", "add", "acme", "Acme") == 0
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "statements",
            "supersede",
            "stm-000001",
            "--reason",
            "docket found late",
            "--force",
        )
        == 0
    )
    assert "stm-000002" in capsys.readouterr().out
    assert run(ready, "statements", "list", "--party", "ACME") == 0
    assert "stm-000002" in capsys.readouterr().out


def test_a_clean_count_reports_that_nothing_was_booked(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "types",
            "add",
            "CRATE",
            "Crate",
            "--tracking",
            "pooled",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "10",
            "--on",
            "2026-01-01",
        )
        == 0
    )
    assert run(ready, "--actor", SIGNER, "counts", "open", "--type", "CRATE") == 0
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "counts",
            "record",
            "cnt-000001",
            "--type",
            "CRATE",
            "--counted",
            "10",
        )
        == 0
    )
    assert run(ready, "--actor", SIGNER, "counts", "close", "cnt-000001") == 0
    capsys.readouterr()
    assert run(ready, "--actor", SIGNER, "counts", "post", "cnt-000001") == 0
    assert "no variance to book" in capsys.readouterr().out


def test_export_movements_writes_the_journal(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_one_issue(ready)
    target = tmp_path / "journal.csv"
    assert (
        run(
            ready,
            "ledger",
            "export-movements",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 2 movement(s)" in capsys.readouterr().out
    lines = target.read_text().splitlines()
    assert lines[0].startswith("movement_id,occurred_on,kind,type_code,quantity")
    assert "intake" in lines[1]
    assert "issue" in lines[2]
    assert ",ACME," in lines[2]


def test_export_movements_refuses_a_reversed_period(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert (
        run(
            ready,
            "ledger",
            "export-movements",
            "--from",
            "2026-02-01",
            "--to",
            "2026-01-01",
            "--out",
            str(tmp_path / "journal.csv"),
        )
        == 2
    )
    assert "report.period_out_of_order" in capsys.readouterr().err


def test_export_writes_the_whole_ledger(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_one_issue(ready)
    capsys.readouterr()
    target = tmp_path / "ledger.json"
    assert run(ready, "ledger", "export", "--out", str(target)) == 0
    assert "row(s) across" in capsys.readouterr().out
    document = json.loads(target.read_text())
    assert document["format"] == "tarekeep-ledger"
    assert document["schema_version"] >= 1
    assert document["counts"]["movements"] == 2
    assert document["counts"]["containers"] == 1
    assert document["tables"]["parties"][0]["code"] == "ACME"
    assert len(document["tables"]["movements"]) == 2


def test_export_row_counts_match_the_ledger(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_one_issue(ready)
    capsys.readouterr()
    target = tmp_path / "ledger.json"
    assert run(ready, "ledger", "export", "--out", str(target)) == 0
    document = json.loads(target.read_text())
    for table, count in document["counts"].items():
        assert len(document["tables"][table]) == count


def test_container_history_shows_every_step(
    ready: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_one_issue(ready)
    capsys.readouterr()
    assert run(ready, "containers", "history", "K-1") == 0
    output = capsys.readouterr().out
    assert "container   K-1" in output
    assert "issue" in output
    assert "ACME" in output
    assert "mov-000002" in output
