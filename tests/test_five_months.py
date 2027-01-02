"""A depot counter from November to March, including old books and closed months."""

from __future__ import annotations

import json
import re
import shlex
import sqlite3
from contextlib import closing
from datetime import date, datetime
from typing import Any

import pytest

from tarekeep.clock import FixedClock
from tarekeep.domain import (
    actors,
    container_types,
    movement_records,
    movements,
    parties,
    pool_balances,
)
from tarekeep.domain.audit_check import verify
from tarekeep.domain.holding_queries import pool_on_site_as_of
from tarekeep.spec.enums import ActorRole, MovementKind, PartyRole, Tracking
from tarekeep.store.migrations import MIGRATIONS, apply_migrations
from tests import test_deposit_desk
from tests.test_deposit_desk import CASH, DAY, NOVEMBER, STOCK, Desk

desk = test_deposit_desk.desk

YARD = ("--type", "KEG", "--quantity")
DECEMBER = ("--from", "2026-12-01", "--to", "2026-12-31")
MARCH = "2027-03-10"
WINDOW = ("--since", "2026-11-01", "--until", "2027-03-31")


def read_on(desk: Desk, day: str, *args: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(desk.call("--json", *args, day=day))
    return result


def test_quarantine_is_part_of_the_pool_until_scrapped(desk: Desk) -> None:
    desk.call("movements", "intake", *YARD, "30", "--on", "2026-11-01")
    for kind in ("release", "scrap"):
        refused = desk.call("movements", kind, *YARD, "40", fails=True)
        assert "0 KEG waiting" in refused and "movements damage" in refused
    desk.call("movements", "damage", *YARD, "5", "--on", "2026-11-10")
    desk.call("movements", "release", *YARD, "1", "--on", "2026-11-09", fails=True)
    assert desk.read("reports", "pool")["pooled"]["KEG"]["total"] == 130
    desk.call("movements", "scrap", *YARD, "5", "--on", "2026-12-10")
    desk.call("movements", "release", *YARD, "1", "--on", "2026-11-29", fails=True)
    assert desk.read("reports", "pool")["pooled"]["KEG"]["on_site"] == 125
    assert desk.read("reports", "quarantine", "--as-of", "2026-11-30")["pooled"][0]["quantity"] == 5
    assert desk.read("reports", "quarantine")["pooled"] == []
    desk.issue()
    desk.call("parties", "add", "ROAD", "Road", "--role", "carrier")
    desk.call("movements", "transfer", "--from", "ACME", "--to", "ROAD", *YARD, "3")
    desk.call("movements", "damage", *STOCK, "1")
    pool = desk.read("reports", "pool")["pooled"]["KEG"]
    assert [
        pool[k] for k in ("on_site", "with_customers", "with_carriers", "quarantine", "total")
    ] == [115, 6, 3, 1, 125]
    desk.call("db", "verify")
    with closing(sqlite3.connect(desk.path)) as db, db:
        db.execute("UPDATE movements SET occurred_on='2026-11-02' WHERE kind='scrap'")
    assert "quarantine_balances" in desk.call("db", "verify", fails=True)


def test_old_scrap_uses_inspection_first_in_date_order(clock: FixedClock) -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        apply_migrations(db, clock, MIGRATIONS[:30])
        signer = actors.create_actor(
            db, clock, name="Desk", role=ActorRole.SUPERVISOR, created_by=None
        )
        keg = container_types.create_type(
            db,
            clock,
            actor=signer,
            code="KEG",
            name="Keg",
            tracking=Tracking.POOLED,
            deposit_cents=3000,
            effective_from=date(2026, 1, 1),
        )
        for day, kind, qty in [
            (1, "intake", 130),
            (3, "damage", 5),
            (2, "scrap", 2),
            (4, "release", 1),
            (5, "scrap", 6),
        ]:
            movement_records.insert(
                db,
                clock,
                actor=signer,
                kind=MovementKind(kind),
                type_id=keg.id,
                quantity=qty,
                from_party_id=None,
                to_party_id=None,
                occurred_on=date(2026, 1, day),
            )
            pool_balances.adjust(
                db,
                type_id=keg.id,
                party_id=None,
                delta=qty if kind in ("intake", "release") else -qty,
            )
        assert pool_balances.total_on_site(db, type_id=keg.id) == 118
        before = list(db.execute("SELECT id,kind,quantity,occurred_on FROM movements ORDER BY id"))
        assert apply_migrations(db, clock) == [31, 32]
        assert apply_migrations(db, clock) == []
        assert (
            list(db.execute("SELECT id,kind,quantity,occurred_on FROM movements ORDER BY id"))
            == before
        )
        assert pool_balances.total_on_site(db, type_id=keg.id) == 122
        assert [pool_on_site_as_of(db, on=date(2026, 1, d))[keg.id] for d in range(1, 6)] == [
            130,
            128,
            123,
            124,
            122,
        ]
        assert verify(db).ok


def test_loss_notice_and_receipt_use_each_price_on_the_lots(desk: Desk) -> None:
    desk.call("parties", "add", "BETA", "Beta")
    desk.call("parties", "rate", "BETA", "KEG", "--from", "2026-11-01", "--deposit", "25")
    beta = ("--party", "BETA", *YARD)
    desk.call("movements", "issue", *beta, "10", "--on", "2026-11-02")
    desk.call("movements", "damage", *beta, "1", "--on", "2026-11-04")
    desk.call("movements", "return", *beta, "1", "--on", "2026-11-05")
    desk.issue("5")
    desk.call(
        "movements", "transfer", "--from", "ACME", "--to", "BETA", *YARD, "5", "--on", "2026-11-26"
    )
    desk.call("types", "rate", "KEG", "--from", "2026-12-01", "--deposit", "35")
    desk.call("movements", "loss", *beta, "13")
    path = desk.path.with_suffix(".html")
    args = ("--party", "BETA", "--since", "2026-11-01", "--out", str(path))
    notice = desk.read("letters", "loss-notice", *args)
    assert notice["containers"] == 13
    assert notice["value_cents"] == 35000
    assert sorted(row["value_cents"] for row in notice["lines"]) == [0, 15000, 20000]
    assert "350.00" in path.read_text(encoding="utf-8")
    statement = desk.read(
        "statements", "generate", "--party", "BETA", "--from", "2026-11-01", "--to", DAY
    )
    assert statement["statement"]["forfeited_value_cents"] == notice["value_cents"]
    receipt = desk.read("letters", "intake-receipt", *args[:-1], str(path.with_name("in.html")))
    assert receipt["released_cents"] == 2500


def test_writeoff_letter_excludes_current_and_legacy_previews(desk: Desk) -> None:
    desk.issue("5")
    desk.call("parties", "add", "BETA", "Beta")
    desk.call("parties", "rate", "BETA", "KEG", "--from", "2026-11-01", "--deposit", "25")
    desk.call("movements", "issue", "--party", "BETA", *YARD, "8", "--on", "2026-11-26")
    desk.call(
        "types",
        "add",
        "TRAY",
        "Tray",
        "--tracking",
        "pooled",
        "--deposit",
        "4.50",
        "--from",
        "2026-01-01",
    )
    tray = ("--type", "TRAY", "--quantity")
    desk.call("movements", "intake", *tray, "10", "--on", "2026-11-01")
    desk.call("movements", "issue", "--party", "ACME", *tray, "10", "--on", "2026-11-02")
    desk.call("reports", "set", "aged_loss.days", "90")
    preview = read_on(desk, MARCH, "reports", "aged-loss")["run"]
    assert (preview["run_id"], preview["quantity"], preview["value_cents"]) == (None, 23, 39500)
    applied = read_on(desk, MARCH, "reports", "aged-loss", "--apply")["run"]
    with closing(sqlite3.connect(desk.path)) as db, db:
        assert db.execute("SELECT COUNT(*) FROM aged_loss_runs").fetchone()[0] == 1
        db.execute(
            "INSERT INTO aged_loss_runs VALUES ('old',?,90,1,3,23,39500,'act-000001',?)",
            (MARCH, MARCH + "T12:00:00+00:00"),
        )
    path = desk.path.with_suffix(".html")
    page = read_on(
        desk, MARCH, "letters", "writeoff-run", "--since", "2027-03-01", "--out", str(path)
    )
    assert len(page["runs"]) == 1
    assert page["runs"][0]["quantity"] == 23
    assert page["value_cents"] == applied["value_cents"] == 39500
    assert "395.00" in path.read_text(encoding="utf-8")
    assert "790.00" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("closed", [False, True])
def test_correct_an_exhausted_lot_then_take_back_an_increase(desk: Desk, closed: bool) -> None:
    original = desk.issue("20")
    desk.call("types", "rate", "KEG", "--deposit", "35", "--from", "2026-11-26")
    desk.call("movements", "issue", *STOCK, "10", "--on", "2026-11-27")
    desk.call("movements", "return", *STOCK, "20", "--on", "2026-11-28")
    if closed:
        desk.call("periods", "close", *NOVEMBER)
    previous = desk.read("reports", "summary", *NOVEMBER)
    correct = ("movements", "correct-quantity", original, "--reason", "docket", "--quantity")
    desk.call(*correct, "18")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 28000
    desk.call(*correct, "22")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 41000
    desk.call("movements", "return", *STOCK, "3")
    final = desk.read(*correct, "20")["movement"]["id"]
    used = desk.read("movements", "show", final)["holdings_consumed"]
    assert [(r["quantity"], r["rate_cents"]) for r in used] == [(2, 3500)]
    assert desk.read("reports", "reconciliation")["owed_cents"] == 24500
    assert desk.read("reports", "summary", *NOVEMBER) == previous
    desk.call("db", "verify")


def test_a_wrong_correction_taken_back_restores_the_same_lots(desk: Desk) -> None:
    original = desk.issue("9")
    desk.call("types", "rate", "KEG", "--deposit", "36", "--from", "2026-11-26")
    desk.call("movements", "issue", *STOCK, "7", "--on", "2026-11-27")
    desk.call("movements", "return", *STOCK, "9", "--on", "2026-11-28")
    correct = ("movements", "correct-quantity", original, "--reason", "docket", "--quantity")
    owed = []
    for quantity in ("7", "9", "5", "7", "12", "9"):
        desk.call(*correct, quantity)
        owed.append(desk.read("reports", "reconciliation")["owed_cents"])
    # 9 is the docket: seven newer kegs at 36.00. Each wrong figure is undone in full.
    assert owed == [18000, 25200, 10800, 18000, 34200, 25200]
    desk.call("db", "verify")


def test_an_issue_keeps_its_corrections_when_its_lot_is_whole_again(desk: Desk) -> None:
    original = desk.issue("9")
    desk.call("movements", "issue", *STOCK, "7", "--on", "2026-11-27")
    returned = desk.read("movements", "return", *STOCK, "9", "--on", "2026-11-28")
    correct = ("movements", "correct-quantity", original, "--reason", "docket", "--quantity")
    desk.call(*correct, "7")
    back = ("movements", "reverse", "--reason", "never came back")
    desk.call(*back, returned["movement"]["id"], "--on", "2026-11-28")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 14 * 3000
    message = desk.call("movements", "reverse", original, "--reason", "void", fails=True)
    desk.call(*correct, "6")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 13 * 3000
    desk.call(*correct, "7")
    hint = message.split("first with movements reverse ")[1].splitlines()[0]
    assert shlex.split(hint)[0] != original
    desk.call("db", "verify")


def test_reverse_the_excess_return_using_the_printed_command(desk: Desk) -> None:
    original = desk.issue("20")
    returned = desk.read("movements", "return", *STOCK, "20", "--on", "2026-11-30")["movement"][
        "id"
    ]
    desk.call("periods", "close", *NOVEMBER)
    args = ("movements", "correct-quantity", original, "--reason", "docket", "--quantity", "18")
    message = desk.call(*args, fails=True)
    assert "only 0 still out" in message
    hint = message.split("with movements reverse ")[1].splitlines()[0]
    assert hint.startswith(returned)
    desk.call("movements", "reverse", *shlex.split(hint))
    desk.call(*args)
    desk.call("movements", "return", *STOCK, "18")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 0
    desk.call("db", "verify")


def test_loss_reports_exclude_reversals_and_never_charge_for_damage_or_scrap(desk: Desk) -> None:
    desk.issue("20")
    loss = desk.read("movements", "loss", *STOCK, "2", "--on", "2026-11-28")["movement"]["id"]
    desk.call("periods", "close", *NOVEMBER)
    past = desk.read("reports", "losses", *NOVEMBER)
    assert past["value_cents"] == 6000
    desk.call("movements", "reverse", loss, "--on", DAY, "--reason", "found")
    credits = desk.read(
        "letters",
        "loss-notice",
        "--party",
        "ACME",
        "--since",
        "2026-12-01",
        "--out",
        str(desk.path.with_name("credit.html")),
    )
    assert credits["containers"] == 0 and credits["value_cents"] == -6000
    assert credits["lines"][0]["how"] == "recovered"
    desk.call("movements", "loss", *STOCK, "15")
    desk.call("movements", "damage", *STOCK, "1")
    desk.call("types", "add", "CYL", "Cylinder", "--deposit", "80")
    desk.call("containers", "register-batch", "C-", "--type", "CYL", "--start", "1", "--count", "1")
    cylinder = ("--type", "CYL", "--serial", "C-1")
    for exit_kind in ("release", "scrap"):
        desk.call("movements", "issue", "--party", "ACME", *cylinder)
        desk.call("movements", "damage", "--party", "ACME", *cylinder)
        desk.call("movements", exit_kind, *cylinder)
    assert desk.read("reports", "losses", *NOVEMBER) == past
    for command, args, total, rows in [
        ("losses", ("--from", "2026-11-01", "--to", "2027-03-31"), "quantity", "rows"),
        ("loss-by-party", WINDOW, "total", "parties"),
        ("loss-by-type", WINDOW, "total", "types"),
        ("loss-months", ("--months", "5"), "quantity", "points"),
    ]:
        report = read_on(desk, MARCH, "reports", command, *args)
        assert (report[total], report["value_cents"]) == (16, 45000)
        assert [
            sum(row[key] for row in report[rows]) for key in ("lost", "damaged", "scrapped")
        ] == [15, 3, 1]
    desk.call("db", "verify")


@pytest.mark.parametrize(
    "scope", [("types", "withdraw-rate"), ("parties", "withdraw-rate", "ACME")]
)
def test_withdraw_only_future_prices_and_sign_the_reason(
    desk: Desk, scope: tuple[str, ...]
) -> None:
    group, _, *subject = scope
    rate = (group, "rate", *subject, "KEG", "--from", "2026-12-01", "--deposit")
    withdraw = (
        *scope,
        "KEG",
        "--from",
        "2026-12-01",
        "--reason",
        "decimal point",
    )
    earlier = "2026-11-15"
    desk.call(*rate, "350", day=earlier)
    if group == "types":
        show = desk.call("types", "show", "KEG", day=earlier)
        assert "30.00" in show and "350.00 from 2026-12-01" in show
    for starts in ("2026-11-30", "2026-12-01"):
        refusal = desk.call(*rate[:-2], starts, "--deposit", "35", day=earlier, fails=True)
        assert f"{group} withdraw-rate" in refusal and "internal.error" not in refusal
    desk.call(*withdraw[:-1], " ", day=earlier, fails=True)
    desk.call(*withdraw, day=earlier)
    desk.call(*rate, "35", day=earlier)
    desk.call(*withdraw, day="2026-12-01", fails=True)
    desk.call("movements", "issue", *STOCK, "1")
    assert desk.read("reports", "reconciliation")["owed_cents"] == 3500
    assert "already carries" in desk.call(*withdraw, day=earlier, fails=True)
    with closing(sqlite3.connect(desk.path)) as db:
        event = db.execute(
            "SELECT * FROM audit_events WHERE action LIKE '%.withdraw_rate'"
        ).fetchall()
    assert len(event) == 1 and "decimal point" in str(event) and "35000" in str(event)
    desk.call("db", "verify")


def promise(desk: Desk, party: str, qty: str) -> str:
    return desk.call(
        "reservations", "add", party, "KEG", "--quantity", qty, "--pickup", DAY
    ).split()[0]


def test_an_issue_respects_other_orders_and_records_the_override(desk: Desk) -> None:
    desk.call("parties", "add", "BETA", "Beta")
    desk.call("movements", "intake", *YARD, "72")
    order = promise(desk, "BETA", "150")
    refusal = desk.call("movements", "issue", *STOCK, "100", fails=True)
    assert all(word in refusal for word in (order, "BETA", "72", "150", "--over-promise"))
    args = ("reservations", "fulfil", order)
    assert "--movement" in desk.call(*args, fails=True)
    move = desk.read("movements", "issue", *STOCK, "100", "--over-promise", "urgent replacement")[
        "movement"
    ]
    assert "urgent replacement" in desk.call("movements", "show", move["id"])
    desk.call(*args, "--movement", move["id"], fails=True)
    desk.call("movements", "return", *STOCK, "100")
    issued = desk.read("movements", "issue", "--party", "BETA", *YARD, "150")["movement"]["id"]
    assert desk.read(*args)["reservation"]["movement_id"] == issued
    assert desk.read("reports", "pool")["pooled"]["KEG"]["on_site"] == 22
    desk.call("db", "verify")


def test_stock_sent_out_before_the_promise_does_not_keep_it(desk: Desk) -> None:
    earlier = desk.issue("10")
    order = promise(desk, "ACME", "10")
    args = ("reservations", "fulfil", order)
    assert "no unused live issue since the promise" in desk.call(*args, fails=True)
    desk.call(*args, "--movement", earlier, fails=True)
    issued = desk.read("movements", "issue", *STOCK, "10")["movement"]["id"]
    assert desk.read(*args)["reservation"]["movement_id"] == issued


def kept_counts(desk: Desk, day: str = DAY) -> tuple[int, int]:
    parties = read_on(desk, day, "reports", "promise-parties", "--since", "2026-12-01")
    pickups = read_on(desk, day, "reports", "pickup-accuracy", "--since", "2026-12-01")
    return sum(row["kept"] for row in parties["parties"]), pickups["kept"]


def test_a_cancelled_issue_opens_its_promise_again(desk: Desk) -> None:
    order = promise(desk, "ACME", "20")
    issue = ("movements", "issue", *STOCK, "20", "--reservation", order)
    first = desk.read(*issue)["movement"]["id"]
    assert kept_counts(desk) == (1, 1)
    answer = desk.call("movements", "reverse", first, "--reason", "van broke down")
    assert f"{order}  open again, 20 promised until 2026-12-20" in answer
    assert kept_counts(desk) == (0, 0)
    desk.call("parties", "add", "BETA", "Beta")
    taken = desk.call("movements", "issue", "--party", "BETA", *YARD, "85", fails=True)
    assert order in taken and "--over-promise" in taken
    second = desk.read(*issue)["movement"]["id"]
    held = desk.read("reservations", "show", order)["reservation"]
    assert (held["status"], held["movement_id"]) == ("fulfilled", second)
    assert kept_counts(desk) == (1, 1)
    desk.call("db", "verify")


def test_an_issue_cancelled_after_the_hold_day_leaves_an_expired_promise(desk: Desk) -> None:
    order = promise(desk, "ACME", "20")
    first = desk.read("movements", "issue", *STOCK, "20", "--reservation", order)["movement"]["id"]
    later = "2026-12-28"
    answer = read_on(desk, later, "movements", "reverse", first, "--reason", "van broke down")
    gone = answer["reservation"]
    assert (gone["status"], gone["movement_id"]) == ("expired", None)
    assert kept_counts(desk, later) == (0, 0)
    desk.call("db", "verify", day=later)


@pytest.mark.parametrize("returned", [False, True])
def test_a_corrected_docket_keeps_its_promise(desk: Desk, returned: bool) -> None:
    order = promise(desk, "ACME", "20")
    first = desk.read("movements", "issue", *STOCK, "20", "--reservation", order)["movement"]["id"]
    if returned:
        desk.call("movements", "return", *STOCK, "1")
    correct = ("movements", "correct-quantity", first, "--quantity", "12", "--reason", "12 loaded")
    booked = desk.read(*correct)["movement"]["id"]
    docket = first if returned else booked
    held = desk.read("reservations", "show", order)["reservation"]
    assert (held["status"], held["movement_id"], held["close_note"]) == (
        "fulfilled",
        docket,
        "12 loaded",
    )
    assert kept_counts(desk) == (1, 1)
    if returned:
        back = (
            "movements",
            "correct-quantity",
            first,
            "--quantity",
            "20",
            "--reason",
            "20 after all",
        )
        desk.call(*back)
        held = desk.read("reservations", "show", order)["reservation"]
        assert (held["movement_id"], held["close_note"]) == (first, f"issued as {first}")
        return
    answer = desk.call("movements", "reverse", docket, "--reason", "van broke down")
    assert f"{order}  open again" in answer
    assert kept_counts(desk) == (0, 0)
    desk.call("db", "verify")


def test_only_unused_live_issues_fit_and_manual_closures_are_separate(desk: Desk) -> None:
    order = promise(desk, "ACME", "10")
    first = desk.read("movements", "issue", *STOCK, "10")["movement"]["id"]
    second = desk.read("movements", "issue", *STOCK, "10")["movement"]["id"]
    args = ("reservations", "fulfil", order)
    ambiguous = desk.call(*args, fails=True)
    assert first in ambiguous and second in ambiguous and "--movement" in ambiguous
    desk.call("movements", "reverse", first, "--reason", "duplicate")
    desk.call(*args, "--movement", first, fails=True)
    desk.call(*args, "--movement", second)
    other = promise(desk, "ACME", "10")
    args = ("reservations", "fulfil", other)
    desk.call(*args, "--movement", second, fails=True)
    desk.call("movements", "issue", *STOCK, "4")
    refused = desk.call(*args, fails=True)
    assert "10" in refused and "4" in refused and "--note" in refused
    desk.call(*args, "--note", "six cancelled")
    manual = promise(desk, "ACME", "5")
    by_hand = ("reservations", "fulfil", manual, "--by-hand")
    desk.call(*by_hand, fails=True)
    assert "nothing was issued" in desk.call(*by_hand, "--note", "used own stock")
    assert desk.read("reports", "pickup-accuracy", "--since", "2026-12-01")["kept"] == 2
    for report, key in (("promise-months", "points"), ("promise-parties", "parties")):
        line = desk.read("reports", report, "--since", "2026-12-01")[key][0]
        assert (line["kept"], line["by_hand"]) == (2, 1)
    totals = desk.read("reports", "promises", *DECEMBER)["total"]
    assert (totals["kept"], totals["by_hand"]) == (20, 5)


@pytest.mark.parametrize(("closed", "found"), [(False, "13"), (True, "13"), (True, "12")])
def test_found_stock_requires_the_loss_to_be_undone_first(
    desk: Desk, closed: bool, found: str
) -> None:
    desk.issue("13")
    desk.call("types", "rate", "KEG", "--deposit", "35", "--from", "2026-12-01")
    count = desk.count("11")
    loss = desk.read("counts", "post", count)["movements"][0]
    page = desk.read(
        "letters", "count-result", "--session", count, "--out", str(desk.path.with_suffix(".html"))
    )
    assert page["lines"][0]["value_cents"] == -6000
    assert desk.read("reports", "count-value", "--since", "2026-12-01")["short_cents"] == -6000
    if closed:
        desk.call("periods", "close", *DECEMBER, day="2027-01-01")
    earlier = desk.read("reports", "reconciliation", "--as-of", "2026-12-31")
    assert earlier["forfeited_cents"] == 6000
    when = "2027-01-02" if closed else DAY
    session = desk.call(
        "counts", "open", "--at-party", "ACME", "--type", "KEG", actor="Stock", day=when
    ).split()[1]
    desk.call(
        "counts", "record", session, "--type", "KEG", "--counted", found, actor="Stock", day=when
    )
    desk.call("counts", "close", session, actor="Stock", day=when)
    problem = desk.call("counts", "post", session, fails=True, day=when)
    assert f"movements reverse {loss}" in problem
    commands = re.findall(r"(?:movements reverse|movements loss|counts cancel) [^.\n]+", problem)
    assert len(commands) == (3 if found == "12" else 2)
    for command in commands:
        desk.call(*shlex.split(command), day=when)
    now = read_on(desk, when, "reports", "reconciliation")
    assert now["forfeited_cents"] == (13 - int(found)) * 3000
    assert now["owed_cents"] == int(found) * 3000
    if closed:
        assert read_on(desk, when, "reports", "reconciliation", "--as-of", "2026-12-31") == earlier
    desk.call("db", "verify", day=when)


@pytest.fixture
def migrated(desk: Desk) -> Desk:
    old = Desk(desk.path.with_name("old.sqlite"), desk.capture)
    clock = FixedClock(datetime.fromisoformat("2026-11-01T08:00:00+00:00"))
    day = clock.now().date()
    with closing(sqlite3.connect(old.path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        apply_migrations(db, clock, MIGRATIONS[:30])
        signer = actors.create_actor(
            db, clock, name="Desk", role=ActorRole.SUPERVISOR, created_by=None
        )
        for code in ("ACME", "DEP"):
            parties.create_party(
                db, clock, actor=signer, code=code, name=code, role=PartyRole.CUSTOMER
            )
        for code, price, qty in (("KEG", 3000, 100), ("CRATE", 450, 17)):
            container_types.create_type(
                db,
                clock,
                actor=signer,
                code=code,
                name=code,
                tracking=Tracking.POOLED,
                deposit_cents=price,
                effective_from=day,
            )
            movements.intake(
                db, clock, actor=signer, type_reference=code, quantity=qty, occurred_on=day
            )
        crate = container_types.require_type(db, "CRATE")
        movement_records.insert(
            db,
            clock,
            actor=signer,
            kind=MovementKind.SCRAP,
            type_id=crate.id,
            quantity=7,
            from_party_id=None,
            to_party_id=None,
            occurred_on=day,
        )
        pool_balances.adjust(db, type_id=crate.id, party_id=None, delta=-7)
        movements.issue(
            db,
            clock,
            actor=signer,
            type_reference="KEG",
            party_reference="ACME",
            quantity=10,
            occurred_on=day,
        )
        movements.hand_over(
            db,
            clock,
            actor=signer,
            type_reference="KEG",
            from_reference="ACME",
            to_reference="DEP",
            quantity=1,
            occurred_on=day,
        )
        # Reproduce the former transfer destination without allowing new transfers to depots.
        db.execute("UPDATE parties SET role='depot' WHERE code='DEP'")
    old.call("db", "migrate", day="2026-11-02")
    return old


def test_old_depot_transfer_has_one_finding_and_a_working_return(migrated: Desk) -> None:
    desk = migrated
    health = desk.call("db", "healthcheck", fails=True).splitlines()
    assert len([line for line in health if line.startswith("ok")]) >= 63
    assert [line.strip() for line in health if line.startswith("FAIL")] == [
        "FAIL  holdings_belong_to_customers"
    ]
    finding = desk.call("db", "verify", fails=True)
    assert "1 finding" in finding
    command = next(
        line.split("Use ")[1] for line in finding.splitlines() if "Use movements return" in line
    )
    desk.call(*shlex.split(command))
    desk.call("db", "verify")
    desk.call("db", "healthcheck")
    assert desk.read("reports", "pool")["pooled"]["KEG"]["on_site"] == 91


@pytest.mark.parametrize("end", ["post", "cancel"])
def test_closed_periods_ignore_previews_and_later_count_changes(desk: Desk, end: str) -> None:
    opened = "2026-11-29"
    session = desk.call("counts", "open", "--type", "KEG", actor="Stock", day=opened).split()[1]
    desk.call(
        "counts", "record", session, "--type", "KEG", "--counted", "100", actor="Stock", day=opened
    )
    desk.call("counts", "close", session, actor="Stock", day=opened)
    desk.call("periods", "close", *NOVEMBER)
    earlier = desk.read("periods", "review", *NOVEMBER)
    args = ("reports", "unposted-counts", "--as-of", "2026-11-30")
    waiting = desk.read(*args)
    assert earlier["open_counts"] == waiting["count"] == 1
    assert waiting["sessions"][0]["days"] == 1
    for _ in range(4):
        desk.call("reports", "aged-loss", "--as-of", "2026-11-30")
    desk.call("counts", end, session, *(("--reason", "recount") if end == "cancel" else ()))
    desk.count("0")
    assert desk.read(*args) == waiting
    assert desk.read("periods", "review", *NOVEMBER) == earlier
    assert desk.read("reports", "unposted-counts", "--as-of", "2026-11-28")["count"] == 0
    assert desk.read("reports", "unposted-counts")["count"] == 1
    with closing(sqlite3.connect(desk.path)) as db:
        assert db.execute("SELECT count(*) FROM aged_loss_runs").fetchone()[0] == 0


def test_receipt_numbers_empty_payouts_and_customer_statements(desk: Desk) -> None:
    assert desk.read("parties", "pay-out")["run"] is None
    assert "No payout number" in desk.call("parties", "pay-out")
    for role in ("carrier", "depot"):
        desk.call("parties", "add", role.upper(), role, "--role", role)
    batch = desk.call("statements", "generate-all", *NOVEMBER)
    assert "created  1" in batch and "failed   0" in batch
    receipt = ("--collected", "--reference", "R1")
    first = desk.read(*CASH, "350", *receipt)["settlement"]["id"]
    refused = desk.call(*CASH, "35", *receipt, fails=True)
    assert first in refused and "--allow-duplicate" in refused
    desk.call("parties", "reverse-settlement", first, "--reason", "wrong price")
    desk.call(*CASH, "35", *receipt)
    assert desk.read("parties", "pay-out")["run"].endswith("000001")


def test_bad_lines_roll_back_the_whole_file_and_allow_a_retry(desk: Desk) -> None:
    path = desk.path.with_suffix(".csv")
    header = "occurred_on,kind,type,quantity,party\n"
    valid = "2026-11-25,issue,KEG,7,ACME\n"
    path.write_text(
        header + valid + "\n2026-11-26,return,KEG,no,ACME\n20261128,return,KEG,3,ACME\n",
        encoding="utf-8-sig",
    )
    args = ("ledger", "import-movements", str(path))
    result = json.loads(desk.call("--json", *args, fails=True))["import"]
    assert result["created"] == 0 and [e["line"] for e in result["errors"]] == [4, 5]
    assert "whole number" in result["errors"][0]["message"]
    assert "YYYY-MM-DD" in result["errors"][1]["message"]
    assert desk.read("reports", "pool")["pooled"]["KEG"]["on_site"] == 100
    path.write_text(
        header + valid + "2026-11-26,return,KEG,2,ACME\n2026-11-28,return,KEG,3,ACME\n",
        encoding="utf-8-sig",
    )
    assert desk.read(*args)["import"]["created"] == 3
    assert desk.read("reports", "pool")["pooled"]["KEG"]["on_site"] == 98
    desk.call("db", "verify")


def test_carrier_prices_are_assigned_before_filtering_and_damage_is_refunded(desk: Desk) -> None:
    desk.call("types", "add", "CYL", "Cylinder", "--deposit", "80")
    desk.call("parties", "add", "CAR", "Carrier", "--role", "carrier")
    desk.call("parties", "add", "BETA", "Beta")
    for party, serial, rate in [("ACME", "Z-1", "50"), ("BETA", "A-1", "70")]:
        desk.call("containers", "register", serial, "--type", "CYL")
        desk.call("parties", "rate", party, "CYL", "--deposit", rate, "--from", DAY)
        desk.call("movements", "issue", "--party", party, "--type", "CYL", "--serial", serial)
        desk.call(
            "movements",
            "transfer",
            "--from",
            party,
            "--to",
            "CAR",
            "--type",
            "CYL",
            "--serial",
            serial,
        )
    assert desk.read("reports", "in-transit")["value_cents"] == 12000
    assert desk.read("reports", "in-transit", "--from", "BETA")["value_cents"] == 7000
    assert desk.read("reports", "rate-discount")["gap_cents"] == 4000
    desk.call("movements", "return", "--party", "CAR", "--type", "CYL", "--serial", "Z-1")
    args = ("--type", "CYL", "--serial", "Z-1")
    for party in ("ACME", "BETA"):
        if party == "BETA":
            desk.call("movements", "release", *args)
        desk.call("movements", "issue", "--party", party, *args)
        desk.call("movements", "damage", "--party", party, *args)
    assert desk.read("reports", "quarantine")["waiting"][0]["value_cents"] == 8000
    for party, count in [("ACME", 0), ("BETA", 1)]:
        path = desk.path.with_name(party + ".html")
        page = desk.read(
            "letters", "quarantine-note", "--party", party, "--on", DAY, "--out", str(path)
        )
        assert page["containers"] == count
        if count:
            assert "no loss charge" in path.read_text(encoding="utf8")


def test_a_mixed_price_count_forfeits_only_the_fifo_deposits(desk: Desk) -> None:
    desk.issue("2")
    desk.call("types", "rate", "KEG", "--from", "2026-12-01", "--deposit", "35")
    desk.call("movements", "issue", *STOCK, "5")
    session = desk.count("4")
    for stage in ("estimate", "posted"):
        if stage == "posted":
            desk.call("counts", "post", session)
        letter = desk.read(
            "letters",
            "count-result",
            "--session",
            session,
            "--out",
            str(desk.path.with_name(stage + ".html")),
        )
        assert letter["lines"][0]["value_cents"] == -9500
    values = desk.read("reports", "count-value", "--since", "2026-12-01")
    assert sorted(line["value_cents"] for line in values["lines"]) == [-6000, -3500]
    assert desk.read("reports", "reconciliation")["forfeited_cents"] == 9500


def test_an_open_count_reads_the_quantity_on_each_day(desk: Desk) -> None:
    session = desk.call("counts", "open", "--type", "KEG", actor="Stock", day="2026-11-28").split()[
        1
    ]
    desk.call(
        "counts",
        "record",
        session,
        "--type",
        "KEG",
        "--counted",
        "98",
        actor="Stock",
        day="2026-11-29",
    )
    args = ("reports", "unposted-counts", "--as-of", "2026-11-30")
    before = desk.read(*args)
    assert before["sessions"][0]["counted"] == 98
    assert before["sessions"][0]["status"] == "open"
    sheet = desk.path.with_suffix(".csv")
    sheet.write_text("type,counted\nKEG,99\n", encoding="utf8")
    desk.call("counts", "import", session, str(sheet), actor="Stock")
    desk.call("counts", "close", session, actor="Stock")
    assert desk.read(*args) == before
    assert desk.read("reports", "unposted-counts")["sessions"][0]["counted"] == 99


def test_five_month_totals_on_a_migrated_book(migrated: Desk) -> None:
    desk = migrated
    desk.call("movements", "return", "--party", "DEP", *YARD, "1", "--on", "2026-11-02")
    desk.call("parties", "add", "BETA", "Beta")
    beta = ("--party", "BETA", *YARD)
    desk.call("parties", "rate", "BETA", "KEG", "--deposit", "25", "--from", "2026-11-01")
    desk.call("movements", "issue", *beta, "9", "--on", "2026-11-03")
    desk.call("movements", "damage", *beta, "1", "--on", "2026-11-04")
    desk.call(
        "movements",
        "issue",
        "--type",
        "CRATE",
        "--party",
        "ACME",
        "--quantity",
        "10",
        "--on",
        "2026-11-03",
    )
    lost = desk.read("movements", "loss", *STOCK, "2", "--on", "2026-11-05")["movement"]["id"]
    desk.call(
        "movements", "transfer", "--from", "ACME", "--to", "BETA", *YARD, "5", "--on", "2026-11-06"
    )
    desk.call("periods", "close", *NOVEMBER)
    november = desk.read("reports", "losses", *NOVEMBER)
    overview = desk.read("reports", "overview", "--as-of", "2026-11-30")
    desk.call("movements", "reverse", lost, "--on", "2026-12-02", "--reason", "found")
    desk.call("movements", "return", *STOCK, "2", "--on", "2026-12-03")
    desk.call("movements", "loss", *beta, "2", "--on", "2026-12-04")
    desk.call("types", "add", "CYL", "Cylinder", "--deposit", "80")
    desk.call("containers", "register", "C-1", "--type", "CYL")
    serial = ("--type", "CYL", "--serial", "C-1")
    for party, exit_kind in (("ACME", "release"), ("BETA", "scrap")):
        desk.call("movements", "issue", "--party", party, *serial)
        desk.call("movements", "damage", "--party", party, *serial)
        desk.call("movements", exit_kind, *serial)
    desk.call("periods", "close", *DECEMBER, day="2027-01-01")
    december = read_on(desk, "2027-01-01", "reports", "summary", *DECEMBER)
    for options in ((), ("--apply",)):
        run = read_on(desk, MARCH, "reports", "aged-loss", *options)["run"]
        assert (run["quantity"], run["value_cents"]) == (23, 39500)
    for command, args, key in [
        ("losses", ("--from", "2026-11-01", "--to", "2027-03-31"), "quantity"),
        ("loss-by-party", WINDOW, "total"),
        ("loss-by-type", WINDOW, "total"),
        ("loss-months", ("--months", "5"), "quantity"),
    ]:
        totals = read_on(desk, MARCH, "reports", command, *args)
        assert (totals[key], totals["value_cents"]) == (33, 45500)
    assert read_on(desk, MARCH, "reports", "reconciliation")["forfeited_cents"] == 45500
    assert read_on(desk, MARCH, "reports", "losses", *NOVEMBER) == november
    assert read_on(desk, MARCH, "reports", "overview", "--as-of", "2026-11-30") == overview
    assert read_on(desk, MARCH, "reports", "summary", *DECEMBER) == december
    desk.call("db", "verify", day=MARCH)
