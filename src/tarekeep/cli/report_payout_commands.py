"""The payout reports: refund runs, the caps that were overridden and the reversals.

Money leaving the depot has its own paper trail, and these read it: what a run paid,
every issue let past a customer's cap with the reason, and every payment undone.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.container_types import require_type
from tarekeep.domain.movements import CapOverride, Reversal, cap_overrides, reversals
from tarekeep.domain.parties import require_party
from tarekeep.domain.payout_runs import runs as payout_runs
from tarekeep.money import format_cents


@reports.command("payouts")
@click.option("--since", "since_text", default=None, help="Only runs opened on or after this day.")
@click.option("--until", "until_text", default=None, help="Only runs opened on or before this day.")
@csv_option
@click.pass_obj
def payouts(
    context: AppContext, since_text: str | None, until_text: str | None, out_path: str | None
) -> None:
    """Every refund run that went out, with what it paid."""
    connection = context.database.connection
    since = None if since_text is None else day_or_today(context, since_text, field="since")
    until = None if until_text is None else day_or_today(context, until_text, field="until")
    recorded = payout_runs(connection, since=since, until=until)
    rows = [
        (
            run_id,
            opened_on.isoformat(),
            str(parties_paid),
            format_cents(total),
            "reversed" if reversed_run else "paid",
            note or "-",
        )
        for run_id, opened_on, note, parties_paid, total, reversed_run in recorded
    ]
    paid = [run[4] for run in recorded if not run[5]]
    payload = {
        "since": None if since is None else since.isoformat(),
        "count": len(rows),
        "total_cents": sum(paid),
        "until": None if until is None else until.isoformat(),
        "runs": [
            {
                "run": run_id,
                "opened_on": opened_on.isoformat(),
                "parties": parties_paid,
                "paid_cents": total,
                "paid": format_cents(total),
                "reversed": reversed_run,
                "note": note,
            }
            for run_id, opened_on, note, parties_paid, total, reversed_run in recorded
        ],
    }
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("RUN", "ON", "PARTIES", "PAID", "STATE", "NOTE"),
        csv_headers=("run", "opened_on", "parties", "paid", "state", "note"),
        empty="no refund run has been paid",
        footer=(f"{format_cents(sum(paid))} paid out in {len(paid)} run(s)",) if rows else (),
        payload=payload,
    )


def _ranked_counts(entries: Iterable[tuple[str, int]]) -> list[tuple[str, list[int]]]:
    """Count entries and containers for each customer or signer, busiest first."""
    totals: dict[str, list[int]] = {}
    for code, quantity in entries:
        counted = totals.setdefault(code, [0, 0])
        counted[0] += 1
        counted[1] += quantity
    return sorted(totals.items(), key=lambda item: (-item[1][0], item[0]))


def _grouped_by_party(
    context: AppContext, entries: list[tuple[str, int]], *, label: str, out_path: str | None
) -> None:
    """Count decisions or corrections per customer: who is being carried, and how often."""
    ordered = _ranked_counts(entries)
    rows = [(code, str(count), str(quantity)) for code, (count, quantity) in ordered]
    payload = {
        "by": "party",
        "count": len(rows),
        label: len(entries),
        "parties": [
            {"party_code": code, label: count, "quantity": quantity}
            for code, (count, quantity) in ordered
        ],
    }
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", label.upper(), "CONTAINERS"),
        csv_headers=("party", label, "containers"),
        empty="nothing to read in the period",
        payload=payload,
    )


def _grouped_by_actor(
    context: AppContext,
    entries: Sequence[CapOverride | Reversal],
    *,
    label: str,
    empty: str,
    out_path: str | None,
) -> None:
    """Count decisions or corrections by the person who signed them."""
    ordered = _ranked_counts((item.signed_by, item.quantity) for item in entries)
    rows = [(name, str(count), str(quantity)) for name, (count, quantity) in ordered]
    payload = {
        "by": "actor",
        "count": len(rows),
        label: len(entries),
        "actors": [
            {"signed_by": name, label: count, "quantity": quantity}
            for name, (count, quantity) in ordered
        ],
    }
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("SIGNED BY", label.upper(), "CONTAINERS"),
        csv_headers=("signed_by", label, "containers"),
        empty=empty,
        payload=payload,
    )


@reports.command("overrides")
@click.option("--from", "from_text", default=None, help="First day to read.")
@click.option("--to", "to_text", default=None, help="Last day to read.")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option(
    "--by-actor",
    "by_actor",
    is_flag=True,
    help="Count the decisions per signer instead of listing them.",
)
@click.option(
    "--by-party",
    "by_party",
    is_flag=True,
    help="Count the decisions per customer instead of listing them.",
)
@click.option(
    "--min-qty",
    "min_quantity",
    type=int,
    default=None,
    help="Only the decisions that let at least this many containers past the cap.",
)
@csv_option
@click.pass_obj
def overrides(
    context: AppContext,
    from_text: str | None,
    to_text: str | None,
    party_reference: str | None,
    type_reference: str | None,
    by_actor: bool,
    by_party: bool,
    min_quantity: int | None,
    out_path: str | None,
) -> None:
    """Every issue that was let past a deposit cap, with the reason and the signer."""
    connection = context.database.connection
    period_start = None if from_text is None else day_or_today(context, from_text, field="from")
    period_end = None if to_text is None else day_or_today(context, to_text, field="to")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    only_type = None if type_reference is None else require_type(connection, type_reference)
    decisions = cap_overrides(
        connection,
        period_start=period_start,
        period_end=period_end,
        party_id=None if only_party is None else only_party.id,
        type_id=None if only_type is None else only_type.id,
        min_quantity=min_quantity,
    )
    if by_actor:
        _grouped_by_actor(
            context,
            decisions,
            label="decisions",
            empty="no cap was set aside in the period",
            out_path=out_path,
        )
        return
    if by_party:
        _grouped_by_party(
            context,
            [(decision.party_code, decision.quantity) for decision in decisions],
            label="decisions",
            out_path=out_path,
        )
        return
    rows = [
        (
            decision.occurred_on.isoformat(),
            decision.party_code,
            decision.type_code,
            str(decision.quantity),
            decision.signed_by,
            decision.note,
        )
        for decision in decisions
    ]
    payload = {
        "count": len(rows),
        "min_quantity": min_quantity,
        "from": None if period_start is None else period_start.isoformat(),
        "to": None if period_end is None else period_end.isoformat(),
        "overrides": [
            {
                "movement_id": decision.movement_id,
                "occurred_on": decision.occurred_on.isoformat(),
                "party_code": decision.party_code,
                "type_code": decision.type_code,
                "quantity": decision.quantity,
                "signed_by": decision.signed_by,
                "note": decision.note,
            }
            for decision in decisions
        ],
    }
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("ON", "PARTY", "TYPE", "QTY", "SIGNED BY", "WHY"),
        csv_headers=("on", "party", "type", "quantity", "signed_by", "why"),
        empty="no cap was set aside in the period",
        footer=(f"{len(rows)} decision(s)",) if rows else (),
        payload=payload,
    )


@reports.command("reversals")
@click.option("--from", "from_text", default=None, help="First day to read.")
@click.option("--to", "to_text", default=None, help="Last day to read.")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option(
    "--by-actor",
    "by_actor",
    is_flag=True,
    help="Count the corrections per signer instead of listing them.",
)
@click.option(
    "--by-party",
    "by_party",
    is_flag=True,
    help="Count the corrections per customer instead of listing them.",
)
@csv_option
@click.pass_obj
def reversals_report(
    context: AppContext,
    from_text: str | None,
    to_text: str | None,
    party_reference: str | None,
    by_actor: bool,
    by_party: bool,
    out_path: str | None,
) -> None:
    """Every movement that was corrected in a period, with who and why."""
    connection = context.database.connection
    period_start = None if from_text is None else day_or_today(context, from_text, field="from")
    period_end = None if to_text is None else day_or_today(context, to_text, field="to")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    corrections = reversals(
        connection,
        period_start=period_start,
        period_end=period_end,
        party_id=None if only_party is None else only_party.id,
    )
    if by_actor:
        _grouped_by_actor(
            context,
            corrections,
            label="corrections",
            empty="no movement was corrected in the period",
            out_path=out_path,
        )
        return
    if by_party:
        _grouped_by_party(
            context,
            [(correction.party_code, correction.quantity) for correction in corrections],
            label="corrections",
            out_path=out_path,
        )
        return
    rows = [
        (
            correction.occurred_on.isoformat(),
            correction.original_id,
            correction.kind,
            correction.party_code,
            str(correction.quantity),
            correction.signed_by,
            correction.reason,
        )
        for correction in corrections
    ]
    payload = {
        "count": len(rows),
        "from": None if period_start is None else period_start.isoformat(),
        "to": None if period_end is None else period_end.isoformat(),
        "reversals": [
            {
                "reversal_id": correction.reversal_id,
                "original_id": correction.original_id,
                "kind": correction.kind,
                "party_code": correction.party_code,
                "quantity": correction.quantity,
                "occurred_on": correction.occurred_on.isoformat(),
                "signed_by": correction.signed_by,
                "reason": correction.reason,
            }
            for correction in corrections
        ],
    }
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("ON", "CORRECTED", "KIND", "PARTY", "QTY", "SIGNED BY", "WHY"),
        csv_headers=("on", "corrected", "kind", "party", "quantity", "signed_by", "why"),
        empty="no movement was corrected in the period",
        footer=(f"{len(rows)} correction(s)",) if rows else (),
        payload=payload,
    )
