"""Refund runs: handing back every deposit a customer is owed, as one batch."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.party_commands import parties
from tarekeep.clock import parse_iso_date
from tarekeep.domain import settlements
from tarekeep.domain.payout_runs import pay_out, rehearse, reverse_run
from tarekeep.domain.payout_runs import runs as payout_runs
from tarekeep.money import format_cents, parse_cents


@parties.command("pay-out")
@click.option(
    "--min",
    "min_text",
    default="0.00",
    show_default=True,
    help="Only the parties owed at least this much.",
)
@click.option("--on", "on_text", default=None, help="The day the money went out.")
@click.option("--note", "note", default=None, help="What the run was for.")
@click.option(
    "--method",
    "method",
    default=None,
    help=f"How the money went out: {', '.join(settlements.PAYMENT_METHODS)}.",
)
@click.option("--dry-run", "dry_run", is_flag=True, help="Show the run without writing it.")
@click.pass_obj
def pay_out_command(
    context: AppContext,
    min_text: str,
    on_text: str | None,
    note: str | None,
    method: str | None,
    dry_run: bool,
) -> None:
    """Hand back every refundable deposit as one run."""
    signer = context.signed_in()
    min_cents = parse_cents(min_text, field="min")
    on = context.clock.now().date() if on_text is None else parse_iso_date(on_text, field="on")
    if dry_run:
        with context.database.transaction() as trial:
            payout = rehearse(
                trial, context.clock, actor=signer, on=on, min_cents=min_cents, method=method
            )
        rows = [(line.party_code, format_cents(line.refundable_cents)) for line in payout.lines]
        lines = list(table(("CODE", "REFUND"), rows))
        if not rows:
            lines.append("nothing to hand back")
        lines.append(f"would pay {format_cents(payout.total_cents)} to {len(rows)} part(ies)")
        emit(
            Report(
                payload={
                    "dry_run": True,
                    "as_of": on.isoformat(),
                    "total_cents": payout.total_cents,
                    "rows": [
                        {"party_code": line.party_code, "refundable_cents": line.refundable_cents}
                        for line in payout.lines
                    ],
                },
                lines=tuple(lines),
            ),
            as_json=context.as_json,
            out=sys.stdout,
        )
        return
    with context.database.transaction() as writing:
        run = pay_out(
            writing,
            context.clock,
            actor=signer,
            on=on,
            min_cents=min_cents,
            note=note,
            method=method,
        )
    rows = [(line.party_code, format_cents(line.refundable_cents)) for line in run.lines]
    lines = list(table(("CODE", "REFUND"), rows))
    if not rows:
        lines.append("nothing to hand back. No payout number was issued.")
    else:
        lines.append(
            f"{run.id} paid {format_cents(run.total_cents)} to {run.party_count} part(ies) "
            f"on {run.opened_on.isoformat()}"
        )
    emit(
        Report(
            payload={
                "run": run.id or None,
                "opened_on": run.opened_on.isoformat(),
                "total_cents": run.total_cents,
                "parties": run.party_count,
                "note": run.note,
                "rows": [
                    {"party_code": line.party_code, "refundable_cents": line.refundable_cents}
                    for line in run.lines
                ],
            },
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("reverse-pay-out")
@click.argument("run_id")
@click.option("--reason", required=True, help="Why the run was wrong.")
@click.option(
    "--on", "on_text", default=None, help="Date for the corrections; the run's day by default."
)
@click.pass_obj
def reverse_pay_out(context: AppContext, run_id: str, reason: str, on_text: str | None) -> None:
    """Undo a whole refund run, one correction per refund it paid."""
    signer = context.signed_in()
    on = None if on_text is None else day_or_today(context, on_text, field="on")
    with context.database.transaction() as connection:
        corrected_run, reversed_cents = reverse_run(
            connection,
            context.clock,
            actor=signer,
            run_id=run_id,
            reason=reason,
            on=on,
        )
    emit(
        Report(
            payload={
                "run": corrected_run,
                "reversed_cents": reversed_cents,
                "reversed": format_cents(reversed_cents),
                "reason": reason,
            },
            lines=(f"{corrected_run}  reversed {format_cents(reversed_cents)}  ({reason})",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )


@parties.command("pay-outs")
@click.pass_obj
def pay_outs(context: AppContext) -> None:
    """Every refund run, newest first, with what it paid."""
    rows = [
        (
            run_id,
            opened_on.isoformat(),
            str(parties_paid),
            format_cents(total),
            "reversed" if reversed_run else "paid",
            note or "-",
        )
        for run_id, opened_on, note, parties_paid, total, reversed_run in payout_runs(
            context.database.connection
        )
    ]
    lines = list(table(("RUN", "ON", "PARTIES", "PAID", "STATE", "NOTE"), rows))
    if not rows:
        lines.append("no refund run has been paid")
    emit(
        Report(
            payload={
                "runs": [
                    {
                        "run": row[0],
                        "opened_on": row[1],
                        "parties": int(row[2]),
                        "paid": row[3],
                    }
                    for row in rows
                ]
            },
            lines=tuple(lines),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
