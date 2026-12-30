"""Disputes through the real entry point."""

from __future__ import annotations

from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path) -> Path:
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
            "2026-12-31",
        )
        == 0
    )
    return db


def test_a_dispute_reads_back(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "we returned 20") == 0
    output = capsys.readouterr().out
    assert "dsp-000001" in output
    assert "stm-000001" in output


def test_the_same_statement_cannot_be_disputed_twice(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong") == 0
    capsys.readouterr()
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong again") == 1
    assert "dispute.already_open" in capsys.readouterr().err


def test_the_list_names_the_party(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong") == 0
    capsys.readouterr()
    assert run(depot, "statements", "disputes") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "open" in output


def test_upholding_points_at_the_correction(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong") == 0
    capsys.readouterr()
    assert (
        run(depot, "statements", "resolve", "dsp-000001", "--upheld", "--note", "dockets agree")
        == 0
    )
    output = capsys.readouterr().out
    assert "upheld" in output
    assert "statements supersede stm-000001" in output


def test_a_resolution_needs_exactly_one_decision(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong") == 0
    capsys.readouterr()
    assert run(depot, "statements", "resolve", "dsp-000001", "--note", "no decision") == 2
    assert (
        run(
            depot, "statements", "resolve", "dsp-000001", "--upheld", "--rejected", "--note", "both"
        )
        == 2
    )


def test_a_rejected_dispute_leaves_the_statement_standing(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong") == 0
    capsys.readouterr()
    assert (
        run(depot, "statements", "resolve", "dsp-000001", "--rejected", "--note", "dockets match")
        == 0
    )
    capsys.readouterr()
    assert run(depot, "statements", "show", "stm-000001") == 0
    assert "issued" in capsys.readouterr().out


def test_an_unknown_dispute_is_unusable_input(depot: Path) -> None:
    assert run(depot, "statements", "resolve", "dsp-000404", "--upheld", "--note", "x") == 2


def test_a_correction_can_answer_the_upheld_dispute(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "we returned 20") == 0
    capsys.readouterr()
    assert (
        run(depot, "statements", "resolve", "dsp-000001", "--upheld", "--note", "dockets agree")
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "statements", "supersede", "stm-000001", "--dispute", "dsp-000001", "--force")
        == 0
    )
    capsys.readouterr()
    assert run(depot, "statements", "disputes", "--status", "upheld") == 0
    listed = capsys.readouterr().out
    assert "dsp-000001" in listed


def test_a_correction_needs_a_reason_or_a_dispute(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "supersede", "stm-000001", "--force") == 2
    assert "input.missing_option" in capsys.readouterr().err


def test_a_rejected_dispute_cannot_explain_a_correction(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "statements", "dispute", "stm-000001", "--reason", "wrong") == 0
    capsys.readouterr()
    assert (
        run(depot, "statements", "resolve", "dsp-000001", "--rejected", "--note", "dockets match")
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "statements", "supersede", "stm-000001", "--dispute", "dsp-000001", "--force")
        == 1
    )
    assert "dispute.not_upheld" in capsys.readouterr().err
