"""The governance reports through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import CLI_SIGNER as SIGNER
from tests.conftest import run_cli as run


@pytest.fixture(name="depot")
def depot_fixture(cli_depot: Path) -> Path:
    """The seeded ledger: one crate type at 5.00, ACME holding ten of them."""
    return cli_depot


def test_the_corrections_report_lists_each_one_with_its_receipt(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An auditor asks "show me every correction", not "how much was corrected"."""
    assert run(depot, "parties", "settle", "ACME", "--amount", "40.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settled = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "wrong party") == 0
    capsys.readouterr()

    assert (
        run(
            depot,
            "--json",
            "reports",
            "corrections",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 1
    assert payload["total_cents"] == 4000
    assert payload["corrections"][0]["reverses_settlement_id"] == settled
    assert payload["corrections"][0]["reason"] == "wrong party"


def test_the_corrections_report_can_be_narrowed_to_one_party(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An auditor chasing one customer should not read the whole month."""
    assert run(depot, "parties", "add", "BORE", "Borealis Foods") == 0
    assert run(depot, "parties", "settle", "ACME", "--amount", "10.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settled = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "typo") == 0
    capsys.readouterr()

    assert (
        run(
            depot,
            "--json",
            "reports",
            "corrections",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--party",
            "BORE",
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_overrides_report_shows_the_decision_and_its_signer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "40.00", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()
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
            "--over-cap",
            "owner approved",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "overrides") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["count"] == 1
    assert payload["overrides"][0]["note"] == "owner approved"
    assert payload["overrides"][0]["signed_by"] == SIGNER


def test_a_transfer_can_be_let_past_the_cap_with_a_reason(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "BORE", "Borealis Foods") == 0
    assert (
        run(depot, "parties", "limit", "BORE", "--deposit-limit", "10.00", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()

    assert (
        run(
            depot,
            "movements",
            "transfer",
            "--type",
            "CRATE",
            "--from",
            "ACME",
            "--to",
            "BORE",
            "--quantity",
            "4",
            "--on",
            "2026-12-03",
            "--over-cap",
            "carrier pickup",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "overrides") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 1
    assert payload["overrides"][0]["party_code"] == "BORE"


def test_the_overrides_report_counts_the_decisions_per_signer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "40.00", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    for day in ("2026-12-02", "2026-12-03"):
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
                day,
                "--over-cap",
                "owner approved",
            )
            == 0
        )
        capsys.readouterr()

    assert run(depot, "--json", "reports", "overrides", "--by-actor") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["by"] == "actor"
    assert payload["actors"][0]["signed_by"] == SIGNER
    assert payload["actors"][0]["decisions"] == 2


def test_the_reversals_report_lists_the_corrections_of_a_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--kind", "issue") == 0
    issued = json.loads(capsys.readouterr().out)["movements"][0]["id"]

    assert (
        run(
            depot,
            "movements",
            "reverse",
            issued,
            "--reason",
            "wrong party",
            "--on",
            "2026-12-04",
        )
        == 0
    )
    capsys.readouterr()

    assert (
        run(
            depot,
            "--json",
            "reports",
            "reversals",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["count"] == 1
    assert payload["reversals"][0]["original_id"] == issued
    assert payload["reversals"][0]["reason"] == "wrong party"


def test_the_day_book_shows_what_the_shift_corrected(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--kind", "issue") == 0
    issued = json.loads(capsys.readouterr().out)["movements"][0]["id"]
    assert run(depot, "movements", "reverse", issued, "--reason", "wrong party") == 0
    capsys.readouterr()

    assert run(depot, "--json", "reports", "day") == 0
    payload = json.loads(capsys.readouterr().out)

    assert len(payload["corrections"]) == 1
    assert payload["corrected_quantity"] == 10


def test_the_reversals_report_counts_the_corrections_per_signer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--kind", "issue") == 0
    issued = json.loads(capsys.readouterr().out)["movements"][0]["id"]
    assert run(depot, "movements", "reverse", issued, "--reason", "wrong party") == 0
    capsys.readouterr()

    assert run(depot, "--json", "reports", "reversals", "--by-actor") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["by"] == "actor"
    assert payload["actors"][0]["signed_by"] == SIGNER
    assert payload["actors"][0]["corrections"] == 1


def test_the_trail_narrows_to_one_party_and_one_signer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "60.00", "--from", "2026-12-10")
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "trail", "--entity-type", "party") == 0
    everything = json.loads(capsys.readouterr().out)
    assert everything["count"] >= 1

    assert (
        run(depot, "--json", "reports", "trail", "--action", "party.limit", "--actor", SIGNER) == 0
    )
    narrowed = json.loads(capsys.readouterr().out)
    assert narrowed["count"] == 1
    assert narrowed["events"][0]["action"] == "party.limit"


def test_the_handover_page_says_what_the_next_shift_inherits(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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
    capsys.readouterr()
    assert run(depot, "parties", "pay-out", "--on", "2026-12-20") == 0
    capsys.readouterr()

    assert run(depot, "--json", "reports", "handover", "--on", "2026-12-20") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["day"] == "2026-12-20"
    assert payload["payouts"] == 1
    assert payload["payout_cents"] == 3000
    assert payload["refundable_cents"] == 0
    assert payload["quiet"] is True


def test_the_activity_report_counts_the_corrections_of_the_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--kind", "issue") == 0
    issued = json.loads(capsys.readouterr().out)["movements"][0]["id"]
    assert run(depot, "movements", "reverse", issued, "--reason", "wrong party") == 0
    capsys.readouterr()

    assert (
        run(
            depot, "--json", "reports", "activity", "--since", "2026-12-01", "--until", "2026-12-31"
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["corrections"] == 1
    assert payload["clean_movements"] == payload["movements"] - 1


def test_the_governance_reports_group_by_customer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--kind", "issue") == 0
    issued = json.loads(capsys.readouterr().out)["movements"][0]["id"]
    assert run(depot, "movements", "reverse", issued, "--reason", "wrong party") == 0
    capsys.readouterr()
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "40.00", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()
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
            "--over-cap",
            "owner approved",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "overrides", "--by-party") == 0
    over = json.loads(capsys.readouterr().out)
    assert over["by"] == "party"
    assert over["parties"][0]["party_code"] == "ACME"
    assert over["parties"][0]["decisions"] == 1

    assert run(depot, "--json", "reports", "reversals", "--by-party") == 0
    corrected = json.loads(capsys.readouterr().out)
    assert corrected["by"] == "party"
    assert corrected["parties"][0]["corrections"] == 1


def test_the_trail_can_count_the_changes_per_person(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "60.00", "--from", "2026-12-10")
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "trail", "--by-actor") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["by"] == "actor"
    assert payload["actors"][0]["signed_by"] == SIGNER
    assert payload["actors"][0]["events"] >= 1


def test_the_grouped_governance_reports_export_and_say_when_they_are_empty(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty grouped report is a real answer, and the CSV branch has to run too."""
    overrides_csv = tmp_path / "overrides.csv"
    reversals_csv = tmp_path / "reversals.csv"
    trail_csv = tmp_path / "trail.csv"

    assert (
        run(depot, "--json", "reports", "overrides", "--by-party", "--out", str(overrides_csv)) == 0
    )
    empty = json.loads(capsys.readouterr().out)
    assert empty["parties"] == []
    assert overrides_csv.read_text().startswith("party")

    assert (
        run(depot, "--json", "reports", "reversals", "--by-party", "--out", str(reversals_csv)) == 0
    )
    assert json.loads(capsys.readouterr().out)["parties"] == []
    assert reversals_csv.exists()

    assert run(depot, "--json", "reports", "trail", "--by-actor", "--out", str(trail_csv)) == 0
    trail = json.loads(capsys.readouterr().out)
    assert trail["count"] >= 1
    assert trail_csv.read_text().startswith("signed_by")


def test_the_journal_and_the_activity_can_be_written_to_a_csv(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    journal = tmp_path / "journal.csv"
    assert run(depot, "movements", "list", "--out", str(journal)) == 0
    assert journal.read_text().splitlines()[0] == "id,date,kind,quantity,type,from,to"

    activity = tmp_path / "activity.csv"
    assert run(depot, "reports", "activity", "--since", "2026-12-01", "--out", str(activity)) == 0
    assert activity.read_text().splitlines()[0] == "day,movements,quantity"


def test_the_overrides_report_can_keep_only_the_big_decisions(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "40.00", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()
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
            "--over-cap",
            "promised the pallet",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "overrides", "--min-qty", "50") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0
    assert run(depot, "--json", "reports", "overrides", "--min-qty", "5") == 0
    kept = json.loads(capsys.readouterr().out)
    assert kept["min_quantity"] == 5
    assert kept["count"] == 1


def test_the_corrections_report_can_ignore_the_small_ones(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "corrections",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--min",
            "500.00",
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_day_book_can_be_read_for_one_customer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The counter answers "what happened with Acme today", not the whole depot's day."""
    assert run(depot, "--json", "reports", "day", "--on", "2026-12-02") == 0
    whole = json.loads(capsys.readouterr().out)
    assert whole["entered"] or whole["dated"]
    assert run(depot, "--json", "reports", "day", "--on", "2026-12-02", "--party", "ACME") == 0
    narrowed = json.loads(capsys.readouterr().out)
    assert len(narrowed["dated"]) <= len(whole["dated"])
    assert all(
        entry["to_party"] == "ACME" or entry["from_party"] == "ACME" for entry in narrowed["dated"]
    )
