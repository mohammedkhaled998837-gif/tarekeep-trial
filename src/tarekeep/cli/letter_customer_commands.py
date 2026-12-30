"""The pages a customer walks away with.

A demand for the deposit their stock carries, the note the driver counts the van against at the
door, the labels for the serials that came in, and the notice of what was written off. They share
the statement's stylesheet and are written as one self-contained file each, so a printer needs
nothing but the file.
"""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.letter_group import letters
from tarekeep.cli.letter_page import write_page
from tarekeep.cli.output import Report, emit
from tarekeep.clock import parse_iso_date
from tarekeep.domain import counts
from tarekeep.domain.balance_note import balance_note
from tarekeep.domain.count_result import count_result
from tarekeep.domain.delivery_note import delivery_note
from tarekeep.domain.demand_letter import demand_letter
from tarekeep.domain.dispute_answer import dispute_answer, dispute_party_id
from tarekeep.domain.hold_lapse_note import hold_lapse_note
from tarekeep.domain.intake_receipt import intake_receipt
from tarekeep.domain.label_sheet import label_sheet
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.domain.loss_notice import loss_notice
from tarekeep.domain.missed_pickup_note import missed_pickup_note
from tarekeep.domain.overdue_sheet import overdue_sheet
from tarekeep.domain.parties import require_party
from tarekeep.domain.rate_change_letter import rate_change_letter
from tarekeep.domain.refund_offer import refund_offer
from tarekeep.domain.statement_chase import statement_chase
from tarekeep.domain.visit_brief import visit_brief
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@letters.command("demand")
@click.option("--party", "party_reference", required=True, help="Customer the letter is for.")
@click.option("--on", "on_text", default=None, help="Day on the letter; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def demand(context: AppContext, party_reference: str, on_text: str | None, out_path: str) -> None:
    """Write the letter that asks a customer for the deposit their stock carries."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, lots = demand_letter(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        on=on,
    )
    target = write_page(out_path, body)
    total = sum(lot.value_cents for lot in lots)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "lots": len(lots),
                "value_cents": total,
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lots)} lot(s), {format_cents(total)} outstanding",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("delivery-note")
@click.option("--party", "party_reference", required=True, help="Customer the note is for.")
@click.option("--on", "on_text", default=None, help="Day on the note; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def delivery(context: AppContext, party_reference: str, on_text: str | None, out_path: str) -> None:
    """Write the note the driver counts the van against at the door."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, lines = delivery_note(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        phone=party.phone,
        on=on,
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "types": len(lines),
                "quantity": sum(line.quantity for line in lines),
            },
            lines=(f"wrote {target}", f"{party.code}: {len(lines)} type(s) on the note"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("labels")
@click.option("--type", "type_code", required=True, help="Container type the labels are for.")
@click.option("--since", "since_text", required=True, help="First day a serial was registered.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def labels(
    context: AppContext,
    type_code: str,
    since_text: str,
    until_text: str | None,
    out_path: str,
) -> None:
    """Write a sheet of labels for the serials registered in the period."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    body, found = label_sheet(
        context.database.connection, type_code=type_code, since=since, until=until
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "type": type_code,
                "labels": len(found),
            },
            lines=(f"wrote {target}", f"{len(found)} label(s) for {type_code}"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("loss-notice")
@click.option("--party", "party_reference", required=True, help="Customer the notice is for.")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def loss_notice_page(
    context: AppContext,
    party_reference: str,
    since_text: str,
    until_text: str | None,
    out_path: str,
) -> None:
    """Write the notice that tells a customer what was written off against them."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    body, lines = loss_notice(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        since=since,
        until=until,
    )
    target = write_page(out_path, body)
    total = sum(item.value_cents for item in lines)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "since": since.isoformat(),
                "until": until.isoformat(),
                "containers": sum(item.quantity for item in lines),
                "value_cents": total,
                "lines": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {sum(item.quantity for item in lines)} container(s) written off, "
                f"{format_cents(total)} charged",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("dispute-answer")
@click.option("--dispute", "dispute_id", required=True, help="Query the page answers.")
@click.option("--on", "on_text", default=None, help="Day on the page; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def dispute_answer_page(
    context: AppContext, dispute_id: str, on_text: str | None, out_path: str
) -> None:
    """Write the answer to a customer's query on a statement."""
    connection = context.database.connection
    on = day_or_today(context, on_text, field="on")
    party = require_party(connection, dispute_party_id(connection, dispute_id=dispute_id))
    body, answered = dispute_answer(
        connection,
        dispute_id=dispute_id,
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
                "dispute": answered.dispute_id,
                "party": party.code,
                "status": answered.status,
                "resolved": answered.resolution is not None,
            },
            lines=(f"wrote {target}", f"{answered.dispute_id}: {answered.status}"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("rate-change")
@click.option("--party", "party_reference", required=True, help="Customer the letter is for.")
@click.option("--from", "from_text", required=True, help="First day a change applies from.")
@click.option("--on", "on_text", default=None, help="Day on the letter; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def rate_change_page(
    context: AppContext,
    party_reference: str,
    from_text: str,
    on_text: str | None,
    out_path: str,
) -> None:
    """Write the letter that tells a customer their agreed deposit rates."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    since = parse_iso_date(from_text, field="from")
    on = day_or_today(context, on_text, field="on")
    body, changes = rate_change_letter(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        since=since,
        on=on,
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "from": since.isoformat(),
                "changes": [item.payload() for item in changes],
            },
            lines=(f"wrote {target}", f"{party.code}: {len(changes)} rate change(s) since {since}"),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("refund-offer")
@click.option("--party", "party_reference", required=True, help="Customer the offer is for.")
@click.option("--on", "on_text", default=None, help="Day on the page; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def refund_offer_page(
    context: AppContext, party_reference: str, on_text: str | None, out_path: str
) -> None:
    """Write the page that offers a customer the deposit the depot is still holding."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, facts = refund_offer(connection, party_code=party.code, party_name=party.name, on=on)
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                **facts.payload(),
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {format_cents(facts.held_cents)} offered back",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("missed-pickup")
@click.option("--party", "party_reference", required=True, help="Customer the note is for.")
@click.option("--on", "on_text", default=None, help="Day on the note; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def missed_pickup_page(
    context: AppContext, party_reference: str, on_text: str | None, out_path: str
) -> None:
    """Write the note that chases a promise the customer did not come to collect."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, lines = missed_pickup_note(
        connection, party_code=party.code, party_name=party.name, on=on
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "promises": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lines)} promise(s) past their pickup day",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("hold-lapse")
@click.option("--party", "party_reference", required=True, help="Customer the note is for.")
@click.option("--within", "within_days", type=int, default=7, help="Days ahead to warn about.")
@click.option("--on", "on_text", default=None, help="Day on the note; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def hold_lapse_page(
    context: AppContext,
    party_reference: str,
    within_days: int,
    on_text: str | None,
    out_path: str,
) -> None:
    """Write the note that warns a customer their hold is about to lapse."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, lines = hold_lapse_note(
        connection,
        party_code=party.code,
        party_name=party.name,
        on=on,
        within_days=within_days,
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "within_days": within_days,
                "holds": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lines)} hold(s) running out within {within_days} day(s)",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("count-result")
@click.option("--session", "session_id", required=True, help="Count the page reports on.")
@click.option("--on", "on_text", default=None, help="Day on the page; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def count_result_page(
    context: AppContext, session_id: str, on_text: str | None, out_path: str
) -> None:
    """Write the page that tells a customer what the count at their site found."""
    connection = context.database.connection
    on = day_or_today(context, on_text, field="on")
    session = counts.find(connection, session_id)
    if session.location_party_id is None:
        raise InputError(
            f"count {session_id} is the depot's own, so there is no customer to write to",
            code="count.no_site",
            session=session_id,
        )
    party = require_party(connection, session.location_party_id)
    body, lines = count_result(
        connection,
        session_id=session_id,
        party_code=party.code,
        party_name=party.name,
        on=on,
    )
    target = write_page(out_path, body)
    short = sum(item.variance for item in lines if item.variance is not None and item.variance < 0)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "session": session_id,
                "party": party.code,
                "short": abs(short),
                "lines": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lines)} type(s) counted, {abs(short)} short",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("intake-receipt")
@click.option("--party", "party_reference", required=True, help="Customer the receipt is for.")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def intake_receipt_page(
    context: AppContext,
    party_reference: str,
    since_text: str,
    until_text: str | None,
    out_path: str,
) -> None:
    """Write the receipt for the containers a customer brought back."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    body, lines = intake_receipt(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        since=since,
        until=until,
    )
    target = write_page(out_path, body)
    released = sum(item.value_cents for item in lines)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "since": since.isoformat(),
                "until": until.isoformat(),
                "containers": sum(item.quantity for item in lines),
                "released_cents": released,
                "lines": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {sum(item.quantity for item in lines)} container(s) back, "
                f"{format_cents(released)} released",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("balance-note")
@click.option("--party", "party_reference", required=True, help="Customer the page is for.")
@click.option("--on", "on_text", default=None, help="Day on the page; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def balance_note_page(
    context: AppContext, party_reference: str, on_text: str | None, out_path: str
) -> None:
    """Write the page that puts one customer's account on a single sheet."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, facts, lines = balance_note(
        connection,
        party_id=party.id,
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
                "party": party.code,
                "on": on.isoformat(),
                **facts.payload(),
                "types": [item.payload() for item in lines],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {format_cents(facts.owed_cents)} deposit, "
                f"{format_cents(facts.standing_cents)} the balance",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("visit-brief")
@click.option("--party", "party_reference", required=True, help="Customer the brief is for.")
@click.option("--within", "within_days", type=int, default=14, help="Days ahead for promises.")
@click.option("--on", "on_text", default=None, help="Day of the visit; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def visit_brief_page(
    context: AppContext,
    party_reference: str,
    within_days: int,
    on_text: str | None,
    out_path: str,
) -> None:
    """Write the brief a rep reads before walking into a customer."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    body, facts, held = visit_brief(
        connection,
        party_id=party.id,
        party_code=party.code,
        party_name=party.name,
        on=on,
        within_days=within_days,
    )
    target = write_page(out_path, body)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "on": on.isoformat(),
                **facts.payload(),
                "types": [item.payload() for item in held],
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {format_cents(facts.stock_cents)} out, "
                f"{facts.promises_due} promise(s) running out, "
                f"{facts.open_queries} query(ies) open",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("statement-chase")
@click.option("--party", "party_reference", required=True, help="Customer the chase is for.")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--on", "on_text", default=None, help="Day on the letter; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def statement_chase_page(
    context: AppContext,
    party_reference: str,
    since_text: str,
    on_text: str | None,
    out_path: str,
) -> None:
    """Write the letter that asks a customer to settle the statements already sent."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    since = parse_iso_date(since_text, field="since")
    on = day_or_today(context, on_text, field="on")
    if since > on:
        raise InputError("since is after on", code="input.range_backwards")
    body, open_statements = statement_chase(
        connection,
        party_code=party.code,
        party_name=party.name,
        on=on,
        since=since,
    )
    target = write_page(out_path, body)
    total = sum(item.closing_cents for item in open_statements)
    emit(
        Report(
            payload={
                "written": str(target),
                "bytes": len(body),
                "party": party.code,
                "on": on.isoformat(),
                "statements": [item.payload(on) for item in open_statements],
                "total_cents": total,
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(open_statements)} statement(s) open, "
                f"{format_cents(total)} asked for",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@letters.command("overdue-notice")
@click.option("--party", "party_reference", required=True, help="Customer the notice is for.")
@click.option("--over", "over_days", type=int, default=30, help="Days out before it counts.")
@click.option("--on", "on_text", default=None, help="Day on the notice; today by default.")
@click.option("--out", "out_path", required=True, help="HTML file to write.")
@click.pass_obj
def overdue_notice_page(
    context: AppContext,
    party_reference: str,
    over_days: int,
    on_text: str | None,
    out_path: str,
) -> None:
    """Write the notice that tells a customer their stock has been out too long."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    on = day_or_today(context, on_text, field="on")
    _body, all_lines = overdue_sheet(connection, on=on, over_days=over_days)
    lines = tuple(item for item in all_lines if item.party_code == party.code)
    if not lines:
        raise InputError(
            f"{party.code} has nothing out longer than {over_days} day(s)",
            code="holding.none_overdue",
            party=party.code,
        )
    body: list[str] = [
        paragraph(f"{party.name} ({party.code})"),
        heading_line("Stock that has been out too long"),
        *detail_list(
            [
                ("Day", on.isoformat()),
                ("Lots", str(len(lines))),
                ("Containers", str(sum(item.quantity for item in lines))),
                ("Oldest", f"since {min(item.issued_on for item in lines).isoformat()}"),
            ]
        ),
        paragraph(
            "These containers have been with you longer than we hold stock for. "
            "Tell us when they are coming back, or we will charge the deposit on them."
        ),
        *rows_table(
            ("TYPE", "QUANTITY", "OUT SINCE", "DAYS"),
            [
                (
                    item.type_code,
                    str(item.quantity),
                    item.issued_on.isoformat(),
                    str(item.days_out(on)),
                )
                for item in lines
            ],
        ),
    ]
    body_page = page(title=f"Overdue stock {party.code}", heading="Overdue stock", lines=body)
    target = write_page(out_path, body_page)
    emit(
        Report(
            payload={
                "written": str(target),
                "party": party.code,
                "on": on.isoformat(),
                "over_days": over_days,
                "containers": sum(item.quantity for item in lines),
                "lots": len(lines),
            },
            lines=(
                f"wrote {target}",
                f"{party.code}: {len(lines)} lot(s), "
                f"{sum(item.quantity for item in lines)} container(s) out too long",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
