"""Labels on a customer: who is a wholesaler, who is on stop."""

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
    """Two customers with nothing on them yet."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
    return db


def test_a_label_can_be_put_on_and_read_back(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    assert "ACME  wholesale" in capsys.readouterr().out
    assert run(depot, "parties", "tags", "ACME") == 0
    assert "wholesale" in capsys.readouterr().out


def test_two_spellings_of_one_label_are_one_label(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "tag", "ACME", "On Stop") == 0
    capsys.readouterr()
    assert run(depot, "parties", "tag", "ACME", "on   stop") == 0
    assert "on stop" in capsys.readouterr().out
    assert run(depot, "--json", "parties", "tags", "ACME") == 0
    assert [row["tag"] for row in json.loads(capsys.readouterr().out)["tags"]] == ["on stop"]


def test_several_labels_go_on_in_one_call(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "tag", "ACME", "wholesale", "ramadan") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "tags", "ACME") == 0
    tags = [row["tag"] for row in json.loads(capsys.readouterr().out)["tags"]]
    assert sorted(tags) == ["ramadan", "wholesale"]


def test_the_list_narrows_to_one_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "list", "--tag", "wholesale") == 0
    listed = [row["code"] for row in json.loads(capsys.readouterr().out)["parties"]]
    assert listed == ["ACME"]


def test_every_label_in_use_is_counted(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "tag", "ACME", "wholesale", "ramadan") == 0
    assert run(depot, "parties", "tag", "NILE", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "tags") == 0
    counts = {row["tag"]: row["parties"] for row in json.loads(capsys.readouterr().out)["tags"]}
    assert counts == {"wholesale": 2, "ramadan": 1}


def test_a_label_that_stopped_being_true_comes_off(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "tag", "ACME", "on stop") == 0
    capsys.readouterr()
    assert run(depot, "parties", "untag", "ACME", "on stop") == 0
    assert "removed" in capsys.readouterr().out
    assert run(depot, "parties", "tags", "ACME") == 0
    assert "carries no tag" in capsys.readouterr().out


def test_removing_a_label_that_was_never_there_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "untag", "ACME", "ghost") != 0
    assert "not tagged" in capsys.readouterr().err


def test_an_empty_label_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "tag", "ACME", "   ") != 0
    assert "cannot be empty" in capsys.readouterr().err


def test_the_reports_read_one_label_at_a_time(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-09-20",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-09-21",
        )
        == 0
    )
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "top-parties", "--tag", "wholesale") == 0
    assert [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]] == ["ACME"]
    assert run(depot, "--json", "reports", "top-parties", "--tag", "retail") == 0
    assert json.loads(capsys.readouterr().out)["parties"] == []
    assert run(depot, "--json", "reports", "dormant", "--tag", "wholesale") == 0
    assert [row["party"] for row in json.loads(capsys.readouterr().out)["quiet"]] == ["ACME"]
    assert run(depot, "--json", "reports", "dormant", "--tag", "retail") == 0
    assert json.loads(capsys.readouterr().out)["quiet"] == []


def test_statements_can_be_issued_for_one_label(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-12-01",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "5",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "statements",
            "generate-all",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
            "--tag",
            "wholesale",
        )
        == 0
    )
    assert "created  1" in capsys.readouterr().out
    assert run(depot, "--json", "statements", "list", "--party", "NILE") == 0
    assert json.loads(capsys.readouterr().out)["statements"] == []


def test_the_journal_can_be_read_by_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-12-01",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            depot,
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
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "movements", "list", "--tag", "wholesale") == 0
    rows = json.loads(capsys.readouterr().out)["movements"]
    assert len(rows) == 1
    assert rows[0]["quantity"] == 10


def test_exposure_can_be_read_by_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-12-01",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            depot,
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
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "exposure", "--tag", "wholesale") == 0
    parties = json.loads(capsys.readouterr().out)["parties"]
    assert [row["code"] for row in parties] == ["ACME"]
    assert parties[0]["value"] == "50.00"


def test_the_money_reports_read_one_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-12-01",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            depot,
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
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "80.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert (
        run(
            depot,
            "parties",
            "settle",
            "NILE",
            "--amount",
            "40.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "takings",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--tag",
            "wholesale",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["rows"][0]["collected_cents"] == 8000
    assert run(depot, "--json", "reports", "payables", "--tag", "wholesale") == 0
    aged = json.loads(capsys.readouterr().out)
    assert [row["party_code"] for row in aged["rows"]] == ["ACME"]


def test_containers_can_be_read_by_the_holders_label(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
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
            "4",
        )
        == 0
    )
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "KEG",
            "--party",
            "ACME",
            "--serial",
            "KEG-1001",
            "--serial",
            "KEG-1002",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "containers", "list", "--tag", "wholesale") == 0
    rows = json.loads(capsys.readouterr().out)["containers"]
    assert len(rows) == 2
    assert {row["state"] for row in rows} == {"issued"}


def test_liability_and_statement_exports_read_one_label(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-12-01",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            depot,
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
    assert (
        run(depot, "statements", "generate-all", "--from", "2026-12-01", "--to", "2026-12-20") == 0
    )
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "liability", "--tag", "wholesale") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party_code"] for row in reading["rows"]] == ["ACME"]
    assert reading["total_value_cents"] == 5000
    target = tmp_path / "lines.csv"
    assert (
        run(
            depot,
            "statements",
            "export",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
            "--out",
            str(target),
            "--tag",
            "wholesale",
        )
        == 0
    )
    assert "wrote" in capsys.readouterr().out
    assert "NILE" not in target.read_text(encoding="utf-8")


def test_reconciliation_reads_one_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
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
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "50",
            "--on",
            "2026-12-01",
        )
        == 0
    )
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            depot,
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
    assert (
        run(
            depot,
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
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "reconciliation", "--tag", "wholesale") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["code"] for row in reading["parties"]] == ["ACME"]
    assert reading["difference_cents"] == 3000


def test_the_cap_report_reads_one_label(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "limit", "ACME", "--deposit-limit", "500.00") == 0
    assert run(depot, "parties", "limit", "NILE", "--deposit-limit", "500.00") == 0
    assert run(depot, "parties", "tag", "ACME", "wholesale") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "headroom", "--tag", "wholesale") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["code"] for row in reading["parties"]] == ["ACME"]
