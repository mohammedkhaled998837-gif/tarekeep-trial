"""The pages the yard works from and the pages the office sends.

A count sheet, a handover, a pool sheet, a promise and a receipt, the statement run, and the notes
that go out with a cap, a quarantine, a refund or a count. They share the statement's stylesheet
and are written as one self-contained file each, so a printer needs nothing but the file.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.letter_group import letters
from tarekeep.cli.letter_page import write_page
from tarekeep.cli.output import Report, emit
from tarekeep.clock import parse_iso_date
from tarekeep.domain import counts
from tarekeep.domain.cap_letter import cap_letter
from tarekeep.domain.count_request import count_request
from tarekeep.domain.count_sheet import count_sheet
from tarekeep.domain.demand_run import demand_run
from tarekeep.domain.handover_sheet import handover_sheet
from tarekeep.domain.load_board import load_board
from tarekeep.domain.overdue_sheet import overdue_sheet
from tarekeep.domain.parties import require_party
from tarekeep.domain.party_limits import limit_in_force
from tarekeep.domain.pool_sheet import pool_sheet
from tarekeep.domain.promise_note import promise_note
from tarekeep.domain.quarantine_note import quarantine_note
from tarekeep.domain.receipt_note import receipt_note
from tarekeep.domain.refund_note import refund_note
from tarekeep.domain.statement_cover import statement_cover
from tarekeep.domain.writeoff_run_note import writeoff_run_note
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@letters.command("count-sheet")
@click.option("--at-party", "party_reference", default=None, help="Site to count; omit for yours.")
@click.option("--on", "on_text", default=None, help="Day on the sheet; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def count_sheet_page(
    context: AppContext, party_reference: str | None, on_text: str | None, out_path: str
) -> None:
    """Write the sheet the yard counts pooled stock against."""
    connection = context.database.connection
    party = None if party_reference is None else require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    where = "the depot" if party is None else f"{party.name} ({party.code})"
    body, lines = count_sheet(
        connection, on=on, where=where, party_id=None if party is None else party.id
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "where": where,
                "types": len(lines),
                "expected": sum(line.expected for line in lines),
            },
            lines=(f"wrote {target}", f"{len(lines)} type(s) to count at {where}"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("handover")
@click.option("--on", "on_text", default=None, help="Day of the handover; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def handover(context: AppContext, on_text: str | None, out_path: str) -> None:
    """Write the page one shift leaves for the next."""
    connection = context.database.connection
    on = day_or_today(context, on_text, field="on")
    attention = _attention(connection, on=on)
    body, facts = handover_sheet(connection, on=on, attention=attention)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "on": on.isoformat(),
                "movements": facts.movements,
                "attention": [what for what, _ in attention],
            },
            lines=(
                f"wrote {target}",
                f"{facts.movements} movement(s) on {on.isoformat()}, "
                f"{len(attention)} item(s) to watch",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


def _attention(connection: sqlite3.Connection, *, on: date) -> list[tuple[str, str]]:
    """The few things the next shift has to pick up, read off the book."""
    day = on.isoformat()
    items: list[tuple[str, str]] = []
    lapsed = connection.execute(
        "SELECT COUNT(*) FROM reservations WHERE status = 'expired' AND date(closed_at) = :day",
        {"day": day},
    ).fetchone()
    if lapsed and int(lapsed[0]):
        items.append(("Promises lapsed", f"{int(lapsed[0])} on {day}"))
    late = connection.execute(
        "SELECT COUNT(*) FROM movements WHERE occurred_on = :day AND over_cap_note IS NOT NULL",
        {"day": day},
    ).fetchone()
    if late and int(late[0]):
        items.append(("Issues past a cap", f"{int(late[0])} on {day}"))
    unreferenced = connection.execute(
        """
        SELECT COUNT(*) FROM settlements
        WHERE occurred_on = :day AND (reference IS NULL OR TRIM(reference) = '')
        """,
        {"day": day},
    ).fetchone()
    if unreferenced and int(unreferenced[0]):
        items.append(("Receipts with no number", f"{int(unreferenced[0])} on {day}"))
    return items


@letters.command("promise")
@click.argument("reservation_id")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def promise(context: AppContext, reservation_id: str, out_path: str) -> None:
    """Write the note that confirms a promise to a customer."""
    body, facts = promise_note(context.database.connection, reservation_id=reservation_id)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "reservation": facts.reservation_id,
                "party": facts.party_code,
                "pickup_day": facts.pickup_day.isoformat(),
            },
            lines=(
                f"wrote {target}",
                f"{facts.party_code}: {facts.quantity} x {facts.type_code} for "
                f"{facts.pickup_day.isoformat()}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("receipt")
@click.argument("settlement_id")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def receipt(context: AppContext, settlement_id: str, out_path: str) -> None:
    """Write the receipt for one deposit payment."""
    body, facts = receipt_note(context.database.connection, settlement_id=settlement_id)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "settlement": facts.settlement_id,
                "party": facts.party_code,
                "amount_cents": facts.amount_cents,
            },
            lines=(
                f"wrote {target}",
                f"{facts.party_code}: {format_cents(facts.amount_cents)} {facts.kind}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("pool-sheet")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def pool_sheet_page(context: AppContext, out_path: str) -> None:
    """Write the sheet that goes on the wall beside the gate."""
    body, lines = pool_sheet(context.database.connection)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "types": len(lines),
                "on_site": sum(line.on_site for line in lines),
                "out": sum(line.out for line in lines),
            },
            lines=(f"wrote {target}", f"{len(lines)} type(s) on the wall sheet"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("overdue")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=30,
    show_default=True,
    help="How many days out counts as too long.",
)
@click.option("--on", "on_text", default=None, help="Day on the sheet; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def overdue(context: AppContext, over_days: int, on_text: str | None, out_path: str) -> None:
    """Write the work list for stock that has been out too long."""
    on = day_or_today(context, on_text, field="on")
    body, lines = overdue_sheet(context.database.connection, on=on, over_days=over_days)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "lots": len(lines),
                "quantity": sum(line.quantity for line in lines),
            },
            lines=(f"wrote {target}", f"{len(lines)} lot(s) to chase"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("statement-run")
@click.option("--since", "since_text", required=True, help="First period end in the run.")
@click.option("--until", "until_text", default=None, help="Last period end; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def statement_run(
    context: AppContext, since_text: str, until_text: str | None, out_path: str
) -> None:
    """Write the covering note that goes out with a run of statements."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    body, lines = statement_cover(context.database.connection, since=since, until=until)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "statements": len(lines),
                "closing_cents": sum(line.closing_cents for line in lines),
            },
            lines=(f"wrote {target}", f"{len(lines)} statement(s) on the covering note"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("cap-warning")
@click.option("--party", "party_reference", required=True, help="Customer the letter is for.")
@click.option("--on", "on_text", default=None, help="Day on the letter; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def cap_warning(
    context: AppContext, party_reference: str, on_text: str | None, out_path: str
) -> None:
    """Write the letter that tells a customer where their deposit cap now stands."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    cap = limit_in_force(connection, party_id=party.id, on=on)
    if cap is None:
        raise InputError(
            f"{party.code} has no deposit cap to warn about",
            code="party.limit_missing",
            party=party.code,
        )
    body, lots = cap_letter(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        on=on,
        limit_cents=cap,
    )
    target = write_page(out_path, body)
    held = sum(lot.value_cents for lot in lots)
    used = (held * 100 // cap) if cap else 0
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "held_cents": held,
                "limit_cents": cap,
                "room_cents": cap - held,
                "used_percent": used,
                "types": [lot.payload() for lot in lots],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {format_cents(held)} held of a {format_cents(cap)} cap ({used}%)",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("quarantine-note")
@click.option("--party", "party_reference", required=True, help="Customer the note is for.")
@click.option("--on", "on_text", default=None, help="Day on the note; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def quarantine(
    context: AppContext, party_reference: str, on_text: str | None, out_path: str
) -> None:
    """Write the note that goes with a customer's containers that are out of service."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, lines = quarantine_note(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        on=on,
    )
    target = write_page(out_path, body)
    oldest = lines[0].days_waiting if lines else 0
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "containers": len(lines),
                "oldest_days": oldest,
                "lines": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lines)} container(s) out of service, "
                f"{oldest} day(s) the longest",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("refund-note")
@click.option("--party", "party_reference", required=True, help="Customer the note is for.")
@click.option("--settlement", "settlement_id", default=None, help="Refund to write up; the latest.")
@click.option("--on", "on_text", default=None, help="Day on the note; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def refund(
    context: AppContext,
    party_reference: str,
    settlement_id: str | None,
    on_text: str | None,
    out_path: str,
) -> None:
    """Write the note that goes with money handed back to a customer."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, facts, lots = refund_note(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        on=on,
        settlement_id=settlement_id,
    )
    target = write_page(out_path, body)
    held = sum(lot.value_cents for lot in lots)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "refund": facts.payload(),
                "held_cents": held,
                "types": [lot.payload() for lot in lots],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {format_cents(facts.amount_cents)} refunded on "
                f"{facts.on.isoformat()}, {format_cents(held)} still held",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("count-request")
@click.option("--session", "session_id", required=True, help="Count the note is written for.")
@click.option("--on", "on_text", default=None, help="Day of the count; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def count_request_command(
    context: AppContext, session_id: str, on_text: str | None, out_path: str
) -> None:
    """Write the note that asks a site to have its stock ready to count."""
    connection = context.database.connection
    on = day_or_today(context, on_text, field="on")
    session = counts.find(connection, session_id)
    if session.location_party_id is None:
        raise InputError(
            f"count {session_id} is the depot's own, so there is no site to write to",
            code="count.no_site",
            session=session_id,
        )
    party = require_party(connection, session.location_party_id)
    body, lines = count_request(
        connection,
        session_id=session_id,
        party_code=party.code,
        party_name=party.name,
        on=on,
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "session": session_id,
                "party": party.code,
                "lines": [item.payload() for item in lines],
                "expected": sum(item.expected for item in lines),
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lines)} type(s), "
                f"{sum(item.expected for item in lines)} container(s) expected",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("demand-run")
@click.option("--on", "on_text", default=None, help="Day of the run; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def demand_run_page(context: AppContext, on_text: str | None, out_path: str) -> None:
    """Write the covering note for a run of demand letters."""
    on = day_or_today(context, on_text, field="on")
    body, lines = demand_run(context.database.connection, on=on)
    target = write_page(out_path, body)
    total = sum(item.value_cents for item in lines)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "on": on.isoformat(),
                "letters": len(lines),
                "containers": sum(item.containers for item in lines),
                "value_cents": total,
                "parties": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{len(lines)} demand(s), {format_cents(total)} asked for",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("writeoff-run")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def writeoff_run_page(
    context: AppContext, since_text: str, until_text: str | None, out_path: str
) -> None:
    """Write the page that records the aged stock written off in a period."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    body, runs = writeoff_run_note(context.database.connection, since=since, until=until)
    target = write_page(out_path, body)
    total = sum(item.value_cents for item in runs)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "since": since.isoformat(),
                "until": until.isoformat(),
                "runs": [item.payload() for item in runs],
                "value_cents": total,
            },
            lines=(
                f"wrote {target}",
                f"{len(runs)} run(s), {format_cents(total)} written off",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("load-board")
@click.option("--on", "on_text", default=None, help="Day of the pickups; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def load_board_page(context: AppContext, on_text: str | None, out_path: str) -> None:
    """Write the board the yard loads from on the morning of the pickups."""
    on = day_or_today(context, on_text, field="on")
    body, lines, types = load_board(context.database.connection, on=on)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "on": on.isoformat(),
                "customers": [item.payload() for item in lines],
                "types": [item.payload() for item in types],
                "containers": sum(item.quantity for item in types),
            },
            lines=(
                f"wrote {target}",
                f"{len(lines)} customer(s), {sum(item.quantity for item in types)} container(s)",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
