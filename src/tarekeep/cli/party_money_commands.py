"""What a party pays and what it owes: agreed prices and deposit money.

Who a party is belongs with the party commands; what it pays for a crate and what
deposit money has actually moved is money, and it is read and written here so the
identity commands stay about identity.
"""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.party_commands import parties
from tarekeep.domain import party_account, settlements
from tarekeep.domain.holding_queries import exposure_cents
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError
from tarekeep.money import format_cents, parse_cents


@parties.command("settle")
@click.argument("reference")
@click.option("--amount", "amount_text", required=True, help="Money that moved, e.g. 50.00.")
@click.option("--collected", "collected", is_flag=True, help="Deposit taken from the party.")
@click.option("--refunded", "refunded", is_flag=True, help="Deposit handed back to the party.")
@click.option("--on", "on_text", default=None, help="The day the money moved.")
@click.option("--reference", "docket", default=None, help="Receipt or transfer number.")
@click.option(
    "--note", "--reason", default=None, help="Reason required above the refundable amount."
)
@click.option("--allow-duplicate", is_flag=True, help="Another payment on the same receipt.")
@click.option(
    "--method",
    "method",
    default=None,
    help=f"How it moved: {', '.join(settlements.PAYMENT_METHODS)}.",
)
@click.pass_obj
def settle(
    context: AppContext,
    reference: str,
    amount_text: str,
    collected: bool,
    refunded: bool,
    on_text: str | None,
    docket: str | None,
    allow_duplicate: bool,
    note: str | None,
    method: str | None,
) -> None:
    """Write down deposit money taken from a party or handed back."""
    signer = context.signed_in()
    if collected == refunded:
        raise InputError(
            "pass exactly one of --collected or --refunded",
            code="input.conflicting_options",
        )
    amount_cents = parse_cents(amount_text, field="amount")
    with context.database.transaction() as connection:
        written = settlements.record(
            connection,
            context.clock,
            actor=signer,
            party_reference=reference,
            kind=settlements.COLLECTED if collected else settlements.REFUNDED,
            amount_cents=amount_cents,
            occurred_on=day_or_today(context, on_text),
            reference=docket,
            allow_duplicate=allow_duplicate,
            note=note,
            method=method,
        )
        held = settlements.cash_held(connection, party_id=written.party_id)
        party = require_party(connection, written.party_id)
    emit(
        Report(
            payload={"settlement": written.payload(), "held_cents": held},
            lines=(
                f"{written.id}  {written.kind}  {format_cents(written.amount_cents)}  "
                f"{party.code}  on {written.occurred_on.isoformat()}"
                + (f"  {written.method}" if written.method else ""),
                f"deposit held for {party.code}: {format_cents(held)}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("account")
@click.argument("reference")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.option("--out", "out_path", default=None, help="Write the movements to this CSV file.")
@click.pass_obj
def account(
    context: AppContext,
    reference: str,
    from_text: str,
    to_text: str,
    out_path: str | None,
) -> None:
    """One party's deposit account for a period: opening, what moved, what is open."""
    period_start = day_or_today(context, from_text, field="from")
    period_end = day_or_today(context, to_text, field="to")
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="input.bad_period",
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
        )
    connection = context.database.connection
    party = require_party(connection, reference)
    page = party_account.build(
        connection,
        party_id=party.id,
        code=party.code,
        period_start=period_start,
        period_end=period_end,
    )
    owed = (
        page.closing_value_cents
        if period_end < context.clock.now().date()
        else exposure_cents(connection, party_id=party.id)
    )
    agrees = party_account.closing_matches_the_lots(page, owed, today=context.clock.now().date())
    lines = [
        f"{party.code}  {page.period_start.isoformat()} to {page.period_end.isoformat()}",
        "",
        f"opening    {format_cents(page.opening_value_cents)}",
        f"issued     {format_cents(page.issued_cents)}  ({page.containers_in} container(s) in)",
        f"refunded   {format_cents(page.refunded_cents)}  ({page.containers_out} container(s) out)",
        f"forfeited  {format_cents(page.forfeited_cents)}",
        f"closing    {format_cents(page.closing_value_cents)}",
        "",
        f"cash in    {format_cents(page.cash_collected_cents)}",
        f"cash out   {format_cents(page.cash_refunded_cents)}",
        f"corrected  {format_cents(page.corrections_cents)}",
        f"held       {format_cents(page.held_cents)} against {format_cents(owed)} owed",
        f"refundable {format_cents(page.refundable_cents)}",
        f"paid out   {format_cents(sum(paid for _, _, paid in page.payouts))}"
        f" in {len(page.payouts)} run(s)",
        f"corrected  {len(page.corrections)} movement(s) in the period",
        f"over cap   {page.overrides} issue(s) let past the cap",
        "",
        f"statements {len(page.statements)}",
        f"disputes   {len(page.disputes)} ({page.open_disputes} open)",
    ]
    if not agrees:
        lines.append(
            "closing does not match the lots: the period ends today or later, "
            "so both numbers describe the same deposit"
        )
    if out_path is not None:
        write_csv(
            out_path,
            headers=("statement", "period_start", "period_end", "status", "closing"),
            rows=[
                (
                    str(statement.id),
                    statement.period_start.isoformat(),
                    statement.period_end.isoformat(),
                    statement.status,
                    format_cents(statement.closing_value_cents),
                )
                for statement in page.statements
            ],
        )
    emit(
        Report(payload=page.payload(), lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("reverse-settlement")
@click.argument("settlement_id")
@click.option("--reason", required=True, help="Why the receipt was wrong.")
@click.option(
    "--on",
    "on_text",
    default=None,
    help="The day to book the correction on; never before the receipt.",
)
@click.pass_obj
def reverse_settlement(
    context: AppContext, settlement_id: str, reason: str, on_text: str | None
) -> None:
    """Correct deposit money written down wrongly, by recording its opposite."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        original = settlements.require(connection, settlement_id)
        written = settlements.reverse(
            connection,
            context.clock,
            actor=signer,
            settlement_id=settlement_id,
            reason=reason,
            on=None if on_text is None else day_or_today(context, on_text, field="on"),
        )
        held = settlements.cash_held(connection, party_id=original.party_id)
        party = require_party(connection, original.party_id)
    emit(
        Report(
            payload={"settlement": written.payload(), "held_cents": held},
            lines=(
                f"{written.id}  {written.kind}  {format_cents(written.amount_cents)}  "
                f"corrects {original.id}",
                f"deposit held for {party.code}: {format_cents(held)}",
            ),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("settlements")
@click.argument("reference")
@click.option("--from", "from_text", default=None, help="First day of the period.")
@click.option("--to", "to_text", default=None, help="Last day of the period.")
@click.option(
    "--corrections", "corrections_only", is_flag=True, help="Only the corrections, not the cash."
)
@click.pass_obj
def settlements_command(
    context: AppContext,
    reference: str,
    from_text: str | None,
    to_text: str | None,
    corrections_only: bool,
) -> None:
    """Deposit money that moved for one party, oldest first."""
    connection = context.database.connection
    party = require_party(connection, reference)
    start = None if from_text is None else day_or_today(context, from_text, field="from")
    end = None if to_text is None else day_or_today(context, to_text, field="to")
    found = settlements.settlements(
        connection, party_id=party.id, period_start=start, period_end=end
    )
    if corrections_only:
        found = [item for item in found if item.reverses_settlement_id is not None]
    rows = [
        (
            item.id,
            item.kind,
            format_cents(item.amount_cents),
            item.occurred_on.isoformat(),
            item.method or "-",
            item.reference or "",
            item.reverses_settlement_id or "",
        )
        for item in found
    ]
    position = settlements.position(connection, party_id=party.id, on=end)
    lines = list(table(("ID", "KIND", "AMOUNT", "ON", "METHOD", "REFERENCE", "CORRECTS"), rows))
    if not rows:
        lines.append(
            f"no correction was written for {party.code}"
            if corrections_only
            else f"no deposit money has moved for {party.code}"
        )
    lines.append("")
    lines.append(f"held       {format_cents(position.held_cents)}")
    lines.append(f"owed back  {format_cents(position.liability_cents)}")
    lines.append(f"forfeited  {format_cents(position.forfeited_cents)}")
    lines.append(f"difference {format_cents(position.difference_cents)}")
    emit(
        Report(
            payload={
                "settlements": [item.payload() for item in found],
                "count": len(found),
                "position": position.payload(),
            },
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
