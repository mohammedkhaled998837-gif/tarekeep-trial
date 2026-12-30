"""The day and the period: what was entered, what was dated, and what came over the counter.

Separate from the loss reports because they answer a different question - traffic and
cash, not what leaked - and because a module that holds both grows past the size the
collector measures. The command line is unchanged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain import (
    daybook,
)
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents

# Set at the bottom of the module: the fact that it imported at all is what
# registers these commands on the reports group.
registered = True


def _day_payload(found: daybook.DayBook) -> dict[str, object]:
    """The day as the JSON body: what was entered, what was dated, and the cash."""
    return {
        "day": found.day.isoformat(),
        "entered": [
            {
                "movement_id": entry.movement_id,
                "kind": entry.kind,
                "type": entry.type_code,
                "quantity": entry.quantity,
                "occurred_on": entry.occurred_on.isoformat(),
                "from_party": entry.from_party,
                "to_party": entry.to_party,
                "actor": entry.actor_name,
                "recorded_at": entry.recorded_at,
            }
            for entry in found.entered
        ],
        "corrections": [
            {
                "movement_id": entry.movement_id,
                "kind": entry.kind,
                "type": entry.type_code,
                "quantity": entry.quantity,
                "actor": entry.actor_name,
                "recorded_at": entry.recorded_at,
            }
            for entry in found.corrections
        ],
        "corrected_quantity": found.corrected_quantity,
        "dated": [
            {
                "movement_id": entry.movement_id,
                "kind": entry.kind,
                "type": entry.type_code,
                "quantity": entry.quantity,
                "from_party": entry.from_party,
                "to_party": entry.to_party,
                "actor": entry.actor_name,
                "recorded_at": entry.recorded_at,
            }
            for entry in found.dated
        ],
        "entered_quantity": found.entered_quantity,
        "dated_quantity": found.dated_quantity,
        "cash_entered": [
            {
                "settlement_id": entry.settlement_id,
                "kind": entry.kind,
                "party": entry.party_code,
                "amount_cents": entry.amount_cents,
                "occurred_on": entry.occurred_on.isoformat(),
                "recorded_at": entry.recorded_at,
                "actor": entry.actor_name,
                "reverses_settlement_id": entry.reverses_settlement_id,
            }
            for entry in found.cash_entered
        ],
        "cash_dated": [
            {
                "settlement_id": entry.settlement_id,
                "kind": entry.kind,
                "party": entry.party_code,
                "amount_cents": entry.amount_cents,
                "occurred_on": entry.occurred_on.isoformat(),
                "recorded_at": entry.recorded_at,
                "actor": entry.actor_name,
                "reverses_settlement_id": entry.reverses_settlement_id,
            }
            for entry in found.cash_dated
        ],
        "cash_entered_cents": found.cash_entered_cents,
        "cash_dated_cents": found.cash_dated_cents,
        "corrections_cents": found.corrections_cents,
    }


def _day_lines(found: daybook.DayBook) -> list[str]:
    """The day as the lines a person at the counter reads."""
    lines = [f"day         {found.day}"]
    lines.append("")
    lines.append(f"entered today ({found.entered_quantity} containers)")
    lines.extend(
        table(
            ("MOVEMENT", "KIND", "TYPE", "QTY", "DATED", "BY"),
            [
                (
                    entry.movement_id,
                    entry.kind,
                    entry.type_code,
                    str(entry.quantity),
                    entry.occurred_on.isoformat(),
                    entry.actor_name,
                )
                for entry in found.entered
            ],
        )
    )
    lines.append("")
    lines.append(f"dated today ({found.dated_quantity} containers)")
    lines.extend(
        table(
            ("MOVEMENT", "KIND", "TYPE", "QTY", "ENTERED", "BY"),
            [
                (
                    entry.movement_id,
                    entry.kind,
                    entry.type_code,
                    str(entry.quantity),
                    entry.recorded_at[:10],
                    entry.actor_name,
                )
                for entry in found.dated
            ],
        )
    )
    lines.append("")
    lines.append(
        f"cash entered today ({format_cents(found.cash_entered_cents)}, "
        f"{len(found.cash_entered)} settlement(s))"
    )
    lines.extend(
        table(
            ("SETTLEMENT", "KIND", "PARTY", "AMOUNT", "DATED", "BY"),
            [
                (
                    entry.settlement_id,
                    entry.kind,
                    entry.party_code,
                    format_cents(entry.amount_cents),
                    entry.occurred_on.isoformat(),
                    entry.actor_name,
                )
                for entry in found.cash_entered
            ],
        )
    )
    if found.corrections:
        lines.append("")
        lines.append(
            f"corrected today ({len(found.corrections)} movement(s), "
            f"{found.corrected_quantity} container(s))"
        )
        lines.extend(
            f"{entry.movement_id:<12} {entry.kind:<10} {entry.type_code:<8} "
            f"{entry.quantity:>5}  {entry.actor_name}"
            for entry in found.corrections
        )
    lines.append("")
    lines.append(
        f"cash dated today ({format_cents(found.cash_dated_cents)}, "
        f"{len(found.cash_dated)} settlement(s))"
    )
    if found.corrections_cents:
        lines.append(
            f"of which {format_cents(found.corrections_cents)} was corrections, not new money"
        )
    return lines


@reports.command("day")
@click.option("--on", "on_text", default=None, help="Day to read; today by default.")
@click.option("--party", "party_reference", default=None, help="Only one customer's entries.")
@click.option("--out", "out_path", default=None, help="Write the day's entries to this CSV file.")
@click.pass_obj
def day_report(
    context: AppContext,
    on_text: str | None,
    party_reference: str | None,
    out_path: str | None,
) -> None:
    """What was entered today, and what was dated today."""
    day = day_or_today(context, on_text)
    party_id = (
        None
        if party_reference is None
        else require_party(context.database.connection, party_reference).id
    )
    found = daybook.day_book(context.database.connection, day=day, party_id=party_id)
    payload = _day_payload(found)
    lines = list(_day_lines(found))
    if out_path is not None:
        rows = (
            [
                (
                    "entered",
                    entry.movement_id,
                    entry.occurred_on.isoformat(),
                    entry.kind,
                    entry.type_code,
                    str(entry.quantity),
                    entry.actor_name,
                )
                for entry in found.entered
            ]
            + [
                (
                    "dated",
                    entry.movement_id,
                    entry.occurred_on.isoformat(),
                    entry.kind,
                    entry.type_code,
                    str(entry.quantity),
                    entry.actor_name,
                )
                for entry in found.dated
            ]
            + [
                (
                    "corrected",
                    entry.movement_id,
                    entry.occurred_on.isoformat(),
                    entry.kind,
                    entry.type_code,
                    str(entry.quantity),
                    entry.actor_name,
                )
                for entry in found.corrections
            ]
        )
        target = write_csv(
            out_path,
            headers=("list", "movement", "occurred_on", "kind", "type", "quantity", "actor"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append("")
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("handover")
@click.option("--on", "on_text", default=None, help="Day to read; today by default.")
@click.option("--out", "out_path", default=None, help="Write the page to this JSON file.")
@click.pass_obj
def handover_report(context: AppContext, on_text: str | None, out_path: str | None) -> None:
    """One day for the shift change: what moved, what was paid, what wants attention."""
    day = day_or_today(context, on_text)
    found = daybook.handover(context.database.connection, day=day)
    payload = found.payload()
    lines = [
        f"handover   {found.day.isoformat()}",
        f"entered    {found.book.entered_quantity} container(s) in "
        f"{len(found.book.entered)} movement(s)",
        f"dated      {found.book.dated_quantity} container(s) in "
        f"{len(found.book.dated)} movement(s)",
        f"corrected  {found.book.corrected_quantity} container(s) in "
        f"{len(found.book.corrections)} correction(s)",
        f"cash in    {format_cents(found.book.cash_entered_cents)}",
        f"cash dated {format_cents(found.book.cash_dated_cents)}",
        f"over cap   {found.overrides} issue(s) let past a cap",
        f"paid back  {format_cents(found.payout_cents)} in {found.payouts} run(s)",
        f"refundable {format_cents(found.refundable_cents)} at the close of the day",
    ]
    if found.quiet:
        lines.append("")
        lines.append("nothing to hand over: no movement, money or decision on this day")
    if out_path is not None:
        target = Path(out_path)
        target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        lines.append("")
        lines.append(f"wrote {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
