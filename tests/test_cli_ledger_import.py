"""Ledger import: the files an operator loads, and the lines the tool refuses."""

from __future__ import annotations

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


def test_import_parties_from_a_file(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_csv(
        tmp_path / "parties.csv",
        "code,name,role\nACME,Acme North,customer\nHAUL,Haul Co,carrier\n",
    )
    assert run(ready, "--actor", SIGNER, "ledger", "import-parties", str(source)) == 0
    output = capsys.readouterr().out
    assert "created  2" in output
    assert "failed   0" in output
    assert run(ready, "parties", "list") == 0
    assert "HAUL" in capsys.readouterr().out


def test_import_reports_the_lines_it_refused(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_csv(tmp_path / "parties.csv", "code,name\nACME,Acme\n1bad,Broken\n")
    assert run(ready, "--actor", SIGNER, "ledger", "import-parties", str(source)) == 1
    captured = capsys.readouterr()
    assert "line 3: input.invalid_code" in captured.out
    assert "import.partial" in captured.err


def test_import_dry_run_writes_nothing(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_csv(tmp_path / "parties.csv", "code,name\nACME,Acme\n")
    assert run(ready, "--actor", SIGNER, "ledger", "import-parties", str(source), "--dry-run") == 0
    assert "created  1" in capsys.readouterr().out
    assert run(ready, "parties", "list") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_import_refuses_a_file_without_its_columns(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_csv(tmp_path / "parties.csv", "code\nACME\n")
    assert run(ready, "--actor", SIGNER, "ledger", "import-parties", str(source)) == 2
    assert "import.missing_columns" in capsys.readouterr().err


def test_import_refuses_a_missing_file(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(ready, "--actor", SIGNER, "ledger", "import-parties", str(tmp_path / "nope.csv")) == 2
    )
    assert "import.missing_file" in capsys.readouterr().err


def test_import_types_from_a_file(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_csv(
        tmp_path / "types.csv",
        "code,name,tracking,deposit\n"
        "KEG50,Fifty litre keg,serial,30.00\n"
        "CRATE,Bakery crate,pooled,5.00\n",
    )
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "ledger",
            "import-types",
            str(source),
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert "created  2" in capsys.readouterr().out
    assert run(ready, "types", "list") == 0
    assert "CRATE" in capsys.readouterr().out


def test_import_types_dry_run_writes_nothing(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_csv(
        tmp_path / "types.csv", "code,name,tracking,deposit\nKEG50,Keg,serial,30.00\n"
    )
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "ledger",
            "import-types",
            str(source),
            "--from",
            "2026-01-01",
            "--dry-run",
        )
        == 0
    )
    capsys.readouterr()
    assert run(ready, "types", "list") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_import_containers_from_a_file(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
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
    source = write_csv(
        tmp_path / "containers.csv",
        "serial,type,acquired\nK-1,KEG50,2026-01-02\nK-2,KEG50,\nk-1,KEG50,\n",
    )
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "ledger",
            "import-containers",
            str(source),
            "--acquired",
            "2026-01-01",
        )
        == 1
    )
    output = capsys.readouterr().out
    assert "created  0" in output
    assert "line 4: container.duplicate_serial" in output
    assert run(ready, "containers", "show", "K-1") != 0
    write_csv(source, "serial,type,acquired\nK-1,KEG50,2026-01-02\nK-2,KEG50,\n")
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "ledger",
            "import-containers",
            str(source),
            "--acquired",
            "2026-01-01",
        )
        == 0
    )
    assert "created  2" in capsys.readouterr().out
    assert run(ready, "containers", "show", "K-1") == 0
    assert "acquired   2026-01-02" in capsys.readouterr().out


def test_import_containers_dry_run_writes_nothing(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(
        ready,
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
    source = write_csv(tmp_path / "containers.csv", "serial,type\nK-1,KEG50\n")
    capsys.readouterr()
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "ledger",
            "import-containers",
            str(source),
            "--dry-run",
        )
        == 0
    )
    assert "created  1" in capsys.readouterr().out
    assert run(ready, "containers", "list") == 0
    assert capsys.readouterr().out.strip() == "(nothing to show)"


def test_import_movements_builds_the_history(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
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
    assert run(ready, "--actor", SIGNER, "parties", "add", "ACME", "Acme") == 0
    source = write_csv(
        tmp_path / "movements.csv",
        "occurred_on,kind,type,quantity,party\n"
        "2026-01-03,intake,PAL,10,\n"
        "2026-01-05,issue,PAL,4,ACME\n"
        "2026-01-09,return,PAL,1,ACME\n",
    )
    capsys.readouterr()
    assert run(ready, "--actor", SIGNER, "ledger", "import-movements", str(source)) == 0
    output = capsys.readouterr().out
    assert "created  3" in output
    assert "failed   0" in output
    assert run(ready, "reports", "exposure") == 0
    assert "15.00" in capsys.readouterr().out


def test_import_movements_reports_the_lines_it_refused(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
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
    assert run(ready, "--actor", SIGNER, "parties", "add", "ACME", "Acme") == 0
    source = write_csv(
        tmp_path / "movements.csv",
        "occurred_on,kind,type,quantity,party\n"
        "2026-01-03,intake,PAL,10,\n"
        "2026-01-05,transfer,PAL,1,ACME\n"
        "2026-01-06,issue,PAL,1,NOPE\n",
    )
    capsys.readouterr()
    assert run(ready, "--actor", SIGNER, "ledger", "import-movements", str(source)) == 1
    output = capsys.readouterr().out
    assert "created  0" in output
    assert "line 3: import.unknown_kind" in output
    assert "line 4: party.unknown" in output
    write_csv(source, "occurred_on,kind,type,quantity,party\n2026-01-03,intake,PAL,10,\n")
    assert run(ready, "--actor", SIGNER, "ledger", "import-movements", str(source)) == 0
    assert "created  1" in capsys.readouterr().out


def test_import_movements_refuses_a_row_inside_a_closed_period(
    ready: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            ready,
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
    assert (
        run(
            ready,
            "--actor",
            SIGNER,
            "periods",
            "close",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
        )
        == 0
    )
    source = write_csv(
        tmp_path / "movements.csv",
        "occurred_on,kind,type,quantity,party\n2026-01-03,intake,PAL,10,\n",
    )
    capsys.readouterr()
    assert run(ready, "--actor", SIGNER, "ledger", "import-movements", str(source)) == 1
    assert "period.closed" in capsys.readouterr().out
