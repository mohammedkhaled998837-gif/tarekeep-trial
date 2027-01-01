"""Statement commands."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit, table
from tarekeep.clock import parse_iso_date
from tarekeep.domain import statement_delivery, statement_staleness, statements
from tarekeep.domain.container_types import require_type
from tarekeep.domain.open_statements import close_statement
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError
from tarekeep.money import format_cents
from tarekeep.spec.models import Statement


@click.group("statements")
def statement_group() -> None:
    """Period statements of what a party held and what it was worth."""


@statement_group.command("generate")
@click.option("--party", "party_reference", required=True, help="Party the statement is for.")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.pass_obj
def generate(
    context: AppContext,
    *,
    party_reference: str,
    from_text: str,
    to_text: str,
) -> None:
    """Issue a statement for a period, refusing one that overlaps another."""
    signer = context.signed_in()
    period_start = parse_iso_date(from_text, field="from")
    period_end = parse_iso_date(to_text, field="to")
    with context.database.transaction() as connection:
        statement = statements.generate(
            connection,
            context.clock,
            actor=signer,
            party_reference=party_reference,
            period_start=period_start,
            period_end=period_end,
        )
    _show(context, statement)


@statement_group.command("generate-all")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.option(
    "--tag",
    "tag",
    default=None,
    help="Only the customers carrying this label, e.g. wholesale.",
)
@click.pass_obj
def generate_all(context: AppContext, from_text: str, to_text: str, tag: str | None) -> None:
    """Issue a statement for every active customer, skipping the ones already covered."""
    signer = context.signed_in()
    period_start = parse_iso_date(from_text, field="from")
    period_end = parse_iso_date(to_text, field="to")
    with context.database.transaction() as connection:
        outcome = statements.generate_for_all(
            connection,
            context.clock,
            actor=signer,
            period_start=period_start,
            period_end=period_end,
            tag=tag,
        )
    lines = [
        f"created  {len(outcome.created)}",
        f"skipped  {len(outcome.skipped)}",
        f"failed   {len(outcome.failed)}",
    ]
    lines.extend(f"skipped  {party}: {code}" for party, code in outcome.skipped)
    lines.extend(f"failed   {party}: {code}" for party, code in outcome.failed)
    emit(
        Report(payload={"batch": outcome.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("close")
@click.argument("statement_id")
@click.option("--reason", required=True, help="Why the statement needs no further payment.")
@click.pass_obj
def close(context: AppContext, statement_id: str, reason: str) -> None:
    """Close an open statement once stock and money have both cleared."""
    with context.signed_transaction() as (connection, signer):
        close_statement(
            connection, context.clock, actor=signer, statement_id=statement_id, reason=reason
        )
    emit(
        Report(
            payload={"statement_id": statement_id, "closed": True},
            lines=(f"{statement_id} closed",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("show")
@click.argument("statement_id")
@click.pass_obj
def show(context: AppContext, statement_id: str) -> None:
    """Show one issued statement with its lines, and whether it is still current."""
    connection = context.database.connection
    statement = statements.find(connection, statement_id)
    _show(context, statement, staleness=statement_staleness.staleness(connection, statement_id))


@statement_group.command("deliver")
@click.argument("statement_id")
@click.option(
    "--method",
    "method",
    required=True,
    help=f"How it went: {', '.join(statement_delivery.DELIVERY_METHODS)}.",
)
@click.option("--to", "recipient", default=None, help="Who took it, if not the party itself.")
@click.option("--on", "on_text", default=None, help="Day it went out; today when left out.")
@click.option("--note", "note", default=None, help="Anything worth remembering about the handover.")
@click.pass_obj
def deliver(
    context: AppContext,
    *,
    statement_id: str,
    method: str,
    recipient: str | None,
    on_text: str | None,
    note: str | None,
) -> None:
    """Record that a statement reached the customer."""
    signer = context.signed_in()
    delivered_on = (
        context.clock.now().date() if on_text is None else parse_iso_date(on_text, field="on")
    )
    with context.database.transaction() as connection:
        delivery = statement_delivery.record(
            connection,
            context.clock,
            actor=signer,
            statement_id=statement_id,
            method=method,
            recipient=recipient,
            note=note,
            delivered_on=delivered_on,
        )
    line = (
        f"{delivery.statement_id}  {delivery.party_code}  "
        f"{delivery.period_start.isoformat()}..{delivery.period_end.isoformat()}  "
        f"{delivery.method} on {delivery.delivered_on.isoformat()}"
    )
    if delivery.recipient is not None:
        line += f"  to {delivery.recipient}"
    emit(
        Report(payload={"delivery": delivery.payload()}, lines=(line,)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("deliveries")
@click.option("--party", "party_reference", required=True, help="Party to list handovers for.")
@click.pass_obj
def deliveries(context: AppContext, party_reference: str) -> None:
    """Every statement handed to one party, newest first."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    found = statement_delivery.for_party(connection, party_id=party.id)
    rows = [
        (
            item.period_start.isoformat(),
            item.period_end.isoformat(),
            item.method,
            item.delivered_on.isoformat(),
            item.recipient or "-",
            item.recorded_by,
        )
        for item in found
    ]
    lines = list(table(("FROM", "TO", "HOW", "WHEN", "TO WHOM", "RECORDED BY"), rows))
    if not rows:
        lines.append(f"nothing has been recorded as handed to {party.code}")
    emit(
        Report(
            payload={"party": party.code, "deliveries": [item.payload() for item in found]},
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("undelivered")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=0,
    show_default=True,
    help="Only statements issued at least this many days ago.",
)
@click.option("--party", "party_reference", default=None, help="Only one customer.")
@click.pass_obj
def undelivered(context: AppContext, over_days: int, party_reference: str | None) -> None:
    """Current statements nobody has recorded handing over."""
    if over_days < 0:
        raise InputError("over-days cannot be negative", code="input.negative_days")
    connection = context.database.connection
    only_party = None if party_reference is None else require_party(connection, party_reference)
    found = statement_delivery.waiting(
        connection,
        today=context.clock.now().date(),
        min_days=over_days,
        party_id=None if only_party is None else only_party.id,
    )
    rows = [
        (
            item.statement_id,
            item.party_code,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            str(item.days_waiting),
        )
        for item in found
    ]
    lines = list(table(("STATEMENT", "PARTY", "PERIOD", "DAYS OUT"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} statement(s) not yet handed over"
        if found
        else "every current statement has been handed over"
    )
    emit(
        Report(
            payload={"waiting": [item.payload() for item in found], "count": len(found)},
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@statement_group.command("stale")
@click.pass_obj
def stale_command(context: AppContext) -> None:
    """Every issued statement that a later movement has made out of date."""
    connection = context.database.connection
    found = statement_staleness.stale_statements(connection)
    rows = [(item.statement_id, str(item.movements_after), item.latest or "-") for item in found]
    payload = {
        "stale": [
            {
                "statement_id": item.statement_id,
                "movements_after": item.movements_after,
                "latest": item.latest,
            }
            for item in found
        ],
        "count": len(found),
    }
    lines = list(table(("STATEMENT", "MOVEMENTS SINCE", "LAST RECORDED"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} statement(s) need reissuing"
        if found
        else "every issued statement still describes its period"
    )
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@statement_group.command("list")
@click.option("--party", "party_reference", required=True, help="Party to list statements for.")
@click.pass_obj
def list_command(context: AppContext, party_reference: str) -> None:
    """List the statements issued to one party."""
    connection = context.database.connection
    party = require_party(connection, party_reference)
    found = statements.for_party(connection, party_id=party.id)
    rows = [
        (
            statement.id or "-",
            statement.period_start.isoformat(),
            statement.period_end.isoformat(),
            format_cents(statement.opening_value_cents),
            format_cents(statement.closing_value_cents),
        )
        for statement in found
    ]
    emit(
        Report(
            payload={
                "statements": [statement.payload() for statement in found],
                "count": len(found),
            },
            lines=tuple(table(("ID", "FROM", "TO", "OPENING", "CLOSING"), rows)),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


def _show(
    context: AppContext,
    statement: Statement,
    *,
    staleness: statement_staleness.Staleness | None = None,
) -> None:
    """Render one statement: totals first, then the movements behind them."""
    connection = context.database.connection
    party = require_party(connection, statement.party_id)
    header = [
        f"statement   {statement.id or '-'}",
        f"party       {party.code}  {party.name}",
        f"period      {statement.period_start.isoformat()} to {statement.period_end.isoformat()}",
        f"opening     {format_cents(statement.opening_value_cents)}",
        f"issued      {format_cents(statement.issued_value_cents)}",
        f"refunded    {format_cents(statement.refunded_value_cents)}",
        f"forfeited   {format_cents(statement.forfeited_value_cents)}",
        f"closing     {format_cents(statement.closing_value_cents)}",
    ]
    payload: dict[str, object] = {"statement": statement.payload()}
    if staleness is not None:
        header.append("current     " + ("no" if staleness.stale else "yes"))
        if staleness.stale:
            header.append(
                f"since then  {staleness.movements_after} movement(s), last recorded "
                f"{staleness.latest}"
            )
        payload["staleness"] = {
            "stale": staleness.stale,
            "movements_after": staleness.movements_after,
            "latest": staleness.latest,
        }
    rows = [
        (
            line.occurred_on.isoformat(),
            line.kind.value,
            require_type(connection, line.type_id).code,
            str(line.quantity),
            format_cents(line.value_cents),
        )
        for line in statement.lines
    ]
    lines = header + list(table(("DATE", "KIND", "TYPE", "QTY", "VALUE"), rows))
    emit(
        Report(payload=payload, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
