"""A delivery of containers registered as one run."""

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
    """One serial-tracked type with nothing registered yet."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "KEG",
            "Steel keg",
            "--tracking",
            "serial",
            "--deposit",
            "40.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    return db


def test_a_whole_delivery_goes_in_with_one_command(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "KEG-",
            "--type",
            "KEG",
            "--start",
            "1001",
            "--count",
            "5",
            "--acquired",
            "2026-12-20",
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "KEG-1001" in output and "KEG-1005" in output
    assert "registered 5 container(s)" in output


def test_the_serials_are_numbered_the_way_the_stamp_reads(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "K-",
            "--type",
            "KEG",
            "--start",
            "7",
            "--count",
            "3",
            "--width",
            "4",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "containers", "list") == 0
    serials = [row["serial"] for row in json.loads(capsys.readouterr().out)["containers"]]
    assert serials == ["K-0007", "K-0008", "K-0009"]


def test_a_batch_that_clashes_writes_nothing(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "containers",
            "register",
            "KEG-1003",
            "--type",
            "KEG",
            "--acquired",
            "2026-12-01",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "KEG-",
            "--type",
            "KEG",
            "--start",
            "1001",
            "--count",
            "5",
        )
        != 0
    )
    assert "already in the pool" in capsys.readouterr().err
    assert run(depot, "--json", "containers", "list") == 0
    assert len(json.loads(capsys.readouterr().out)["containers"]) == 1


def test_a_dry_run_shows_the_run_without_writing_it(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "containers",
            "register-batch",
            "KEG-",
            "--type",
            "KEG",
            "--start",
            "2001",
            "--count",
            "4",
            "--dry-run",
        )
        == 0
    )
    plan = json.loads(capsys.readouterr().out)
    assert plan["count"] == 4
    assert plan["first"] == "KEG-2001"
    assert plan["last"] == "KEG-2004"
    assert run(depot, "--json", "containers", "list") == 0
    assert json.loads(capsys.readouterr().out)["containers"] == []


def test_a_pooled_type_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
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
    capsys.readouterr()
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "CR-",
            "--type",
            "CRATE",
            "--start",
            "1",
            "--count",
            "3",
        )
        != 0
    )
    assert "counted in pools" in capsys.readouterr().err


def test_a_batch_bigger_than_the_floor_allows_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "KEG-",
            "--type",
            "KEG",
            "--start",
            "1",
            "--count",
            "501",
        )
        != 0
    )
    assert "at most 500" in capsys.readouterr().err


def test_the_note_covers_the_whole_run(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "KEG-",
            "--type",
            "KEG",
            "--start",
            "3001",
            "--count",
            "2",
            "--note",
            "blue collar batch",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "containers", "list") == 0
    rows = json.loads(capsys.readouterr().out)["containers"]
    assert {row["note"] for row in rows} == {"blue collar batch"}


def test_a_batch_of_a_retired_type_is_refused_like_a_single_container(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same rule holds on both doors: a retired type takes no new containers.

    Registering one container already refuses a retired type. The batch command is the other
    way in, and it has to refuse the same thing or a delivery walks past the rule.
    """
    assert run(depot, "types", "retire", "KEG") == 0
    capsys.readouterr()
    assert run(depot, "containers", "register", "K-9001", "--type", "KEG") != 0
    assert "type.inactive" in capsys.readouterr().err
    assert (
        run(
            depot,
            "containers",
            "register-batch",
            "K-",
            "--type",
            "KEG",
            "--start",
            "1",
            "--count",
            "2",
        )
        != 0
    )
    assert "type.inactive" in capsys.readouterr().err
