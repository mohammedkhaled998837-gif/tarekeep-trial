"""The payout reports: refund runs, the caps that were overridden and the reversals.

Money leaving the depot has its own paper trail, and these read it: what a run paid,
every issue let past a customer's cap with the reason, and every payment undone.
"""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.container_types import require_type
from tarekeep.domain.movements import CapOverride, Reversal, cap_overrides, reversals
from tarekeep.domain.parties import require_party
from tarekeep.domain.payout_runs import runs as payout_runs
from tarekeep.money import format_cents


@reports.command("payouts")
@click.option("--since", "since_text", default=None, help="Only runs opened on or after this day.")
@click.option("--until", "until_text", default=None, help="Only runs opened on or before this day.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
    lines = list(table(("RUN", "ON", "PARTIES", "PAID", "STATE", "NOTE"), rows))
    if not rows:
        lines.append("no refund run has been paid")
    else:
        lines.append(
            f"{format_cents(sum(total for *_, total in recorded))} paid out in "
            f"{len(recorded)} run(s)"
        )
    payload = {
        "since": None if since is None else since.isoformat(),
        "count": len(rows),
        "total_cents": sum(run[4] for run in recorded),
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
    if out_path is not None:
        target = write_csv(
            out_path, headers=("run", "opened_on", "parties", "paid", "note"), rows=rows
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _grouped_by_party(
    context: AppContext, entries: list[tuple[str, int]], *, label: str, out_path: str | None
) -> None:
    """Count decisions or corrections per customer: who is being carried, and how often."""
    totals: dict[str, list[int]] = {}
    for code, quantity in entries:
        counted = totals.setdefault(code, [0, 0])
        counted[0] += 1
        counted[1] += quantity
    ordered = sorted(totals.items(), key=lambda item: (-item[1][0], item[0]))
    rows = [(code, str(count), str(quantity)) for code, (count, quantity) in ordered]
    lines = list(table(("PARTY", label.upper(), "CONTAINERS"), rows))
    if not rows:
        lines.append("nothing to read in the period")
    payload = {
        "by": "party",
        "count": len(rows),
        label: sum(count for count, _ in totals.values()),
        "parties": [
            {"party_code": code, label: count, "quantity": quantity}
            for code, (count, quantity) in ordered
        ],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("party", label, "containers"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _overrides_by_actor(
    context: AppContext, decisions: list[CapOverride], *, out_path: str | None
) -> None:
    """Who sets the caps aside, counted: the number an owner reads before a review."""
    totals: dict[str, list[int]] = {}
    for decision in decisions:
        counted = totals.setdefault(decision.signed_by, [0, 0])
        counted[0] += 1
        counted[1] += decision.quantity
    ordered = sorted(totals.items(), key=lambda item: (-item[1][0], item[0]))
    rows = [(name, str(count), str(quantity)) for name, (count, quantity) in ordered]
    lines = list(table(("SIGNED BY", "DECISIONS", "CONTAINERS"), rows))
    if not rows:
        lines.append("no cap was set aside in the period")
    payload = {
        "by": "actor",
        "count": len(rows),
        "decisions": sum(count for count, _ in totals.values()),
        "actors": [
            {"signed_by": name, "decisions": count, "quantity": quantity}
            for name, (count, quantity) in ordered
        ],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("signed_by", "decisions", "containers"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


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
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
        _overrides_by_actor(context, decisions, out_path=out_path)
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
    lines = list(table(("ON", "PARTY", "TYPE", "QTY", "SIGNED BY", "WHY"), rows))
    if not rows:
        lines.append("no cap was set aside in the period")
    else:
        lines.append(f"{len(rows)} decision(s)")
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
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("on", "party", "type", "quantity", "signed_by", "why"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _reversals_by_actor(
    context: AppContext, corrections: list[Reversal], *, out_path: str | None
) -> None:
    """Who corrects the most, counted: the number a supervisor reads before a review."""
    totals: dict[str, list[int]] = {}
    for correction in corrections:
        counted = totals.setdefault(correction.signed_by, [0, 0])
        counted[0] += 1
        counted[1] += correction.quantity
    ordered = sorted(totals.items(), key=lambda item: (-item[1][0], item[0]))
    rows = [(name, str(count), str(quantity)) for name, (count, quantity) in ordered]
    lines = list(table(("SIGNED BY", "CORRECTIONS", "CONTAINERS"), rows))
    if not rows:
        lines.append("no movement was corrected in the period")
    payload = {
        "by": "actor",
        "count": len(rows),
        "corrections": sum(count for count, _ in totals.values()),
        "actors": [
            {"signed_by": name, "corrections": count, "quantity": quantity}
            for name, (count, quantity) in ordered
        ],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("signed_by", "corrections", "containers"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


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
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
        _reversals_by_actor(context, corrections, out_path=out_path)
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
    lines = list(table(("ON", "CORRECTED", "KIND", "PARTY", "QTY", "SIGNED BY", "WHY"), rows))
    if not rows:
        lines.append("no movement was corrected in the period")
    else:
        lines.append(f"{len(rows)} correction(s)")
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
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("on", "corrected", "kind", "party", "quantity", "signed_by", "why"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
