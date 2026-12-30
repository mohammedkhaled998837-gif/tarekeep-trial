"""Recording that a statement reached the customer."""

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
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One customer holding ten crates, with a December statement issued."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-12-01")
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
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def statement_id(db: Path, capsys: pytest.CaptureFixture[str]) -> str:
    assert run(db, "--json", "statements", "list", "--party", "ACME") == 0
    return str(json.loads(capsys.readouterr().out)["statements"][0]["id"])


def test_a_statement_starts_out_undelivered(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "undelivered") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "1 statement(s) not yet handed over" in output


def test_recording_the_handover_clears_it_from_the_waiting_list(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement = statement_id(depot, capsys)
    assert (
        run(depot, "statements", "deliver", statement, "--method", "handed", "--on", "2026-12-22")
        == 0
    )
    assert "handed on 2026-12-22" in capsys.readouterr().out
    assert run(depot, "statements", "undelivered") == 0
    assert "every current statement has been handed over" in capsys.readouterr().out


def test_the_handover_is_readable_back_with_who_took_it(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement = statement_id(depot, capsys)
    assert (
        run(
            depot,
            "statements",
            "deliver",
            statement,
            "--method",
            "printed",
            "--to",
            "Hassan the driver",
            "--on",
            "2026-12-22",
            "--note",
            "left at the counter",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "statements", "deliveries", "--party", "ACME") == 0
    delivery = json.loads(capsys.readouterr().out)["deliveries"][0]
    assert delivery["method"] == "printed"
    assert delivery["recipient"] == "Hassan the driver"
    assert delivery["note"] == "left at the counter"
    assert delivery["delivered_on"] == "2026-12-22"


def test_a_statement_is_handed_over_once(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    statement = statement_id(depot, capsys)
    assert run(depot, "statements", "deliver", statement, "--method", "handed") == 0
    capsys.readouterr()
    assert run(depot, "statements", "deliver", statement, "--method", "posted") != 0
    assert "already recorded as handed" in capsys.readouterr().err


def test_a_statement_cannot_go_out_before_its_period_closes(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement = statement_id(depot, capsys)
    assert (
        run(depot, "statements", "deliver", statement, "--method", "handed", "--on", "2026-12-05")
        != 0
    )
    assert "cannot have gone out on 2026-12-05" in capsys.readouterr().err


def test_an_unknown_method_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    statement = statement_id(depot, capsys)
    assert run(depot, "statements", "deliver", statement, "--method", "carrier-pigeon") != 0
    assert "method must be one of" in capsys.readouterr().err


def test_a_superseded_statement_is_not_owed_any_more(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    statement = statement_id(depot, capsys)
    assert (
        run(
            db := depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "2",
        )
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "5", "--on", "2026-12-21")
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "statements",
            "supersede",
            statement,
            "--reason",
            "two crates went out after the cut",
            "--force",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "undelivered") == 0
    waiting = json.loads(capsys.readouterr().out)["waiting"]
    assert [row["statement_id"] for row in waiting] != [statement]
    assert len(waiting) == 1


def test_the_waiting_list_can_ignore_fresh_statements(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "undelivered", "--over-days", "30") == 0
    assert "every current statement has been handed over" in capsys.readouterr().out


def test_the_waiting_list_can_be_narrowed_to_one_customer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "NILE", "Nile Grocers") == 0
    assert (
        run(
            db := depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "3",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "NILE",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "undelivered", "--party", "ACME") == 0
    waiting = json.loads(capsys.readouterr().out)["waiting"]
    assert [row["party"] for row in waiting] == ["ACME"]


def test_a_whole_print_run_is_recorded_in_one_go(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "NILE", "Nile Grocers") == 0
    assert (
        run(
            db := depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "3",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "NILE",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "statements", "deliver-batch", "--method", "printed", "--on", "2026-12-22") == 0
    assert "recorded 2 statement(s)" in capsys.readouterr().out
    assert run(db, "statements", "undelivered") == 0
    assert "every current statement has been handed over" in capsys.readouterr().out


def test_a_run_with_nothing_waiting_says_so(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "statements",
            "deliver",
            statement_id(depot, capsys),
            "--method",
            "handed",
            "--on",
            "2026-12-22",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "statements", "deliver-batch", "--method", "printed", "--on", "2026-12-23") == 0
    )
    assert "nothing waiting" in capsys.readouterr().out


def test_a_run_can_be_narrowed_to_one_customer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "NILE", "Nile Grocers") == 0
    assert (
        run(
            db := depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "3",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "NILE",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            db,
            "--json",
            "statements",
            "deliver-batch",
            "--method",
            "handed",
            "--on",
            "2026-12-22",
            "--party",
            "ACME",
        )
        == 0
    )
    delivered = json.loads(capsys.readouterr().out)["deliveries"]
    assert [row["party"] for row in delivered] == ["ACME"]


def test_a_replaced_statement_cannot_be_recorded_as_handed_over(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The replacement is the page the customer is owed; the old one is not a handover."""
    statement = statement_id(depot, capsys)
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "2",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "statements",
            "supersede",
            statement,
            "--reason",
            "two crates went out",
            "--force",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "statements",
            "deliver",
            statement,
            "--method",
            "emailed",
            "--on",
            "2026-12-27",
        )
        == 1
    )
    assert "not the page the customer is owed" in capsys.readouterr().err
