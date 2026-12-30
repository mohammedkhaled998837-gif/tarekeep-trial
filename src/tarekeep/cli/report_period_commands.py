"""The period and the money: one month end to end, promises, deposit cash."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain import promise_outcomes, settlements, summary
from tarekeep.domain.parties import require_party
from tarekeep.errors import InputError
from tarekeep.money import format_cents, parse_cents


@reports.command("summary")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", default=None, help="Last day of the period; today by default.")
@click.option("--out", "out_path", default=None, help="Write the summary to this JSON file.")
@click.pass_obj
def summary_report(
    context: AppContext, from_text: str, to_text: str | None, out_path: str | None
) -> None:
    """One period end to end: what moved, what was issued, and what the book was worth."""
    found = summary.summarise(
        context.database.connection,
        period_start=parse_iso_date(from_text, field="from"),
        period_end=day_or_today(context, to_text),
    )
    payload = found.payload()
    lines = [
        f"period      {found.period_start} to {found.period_end}",
        f"opening     {format_cents(found.opening_cents)}",
        f"closing     {format_cents(found.closing_cents)}",
        f"moved       {format_cents(found.moved_cents)}",
        f"movements   {found.movements} ({found.quantity} containers)",
        f"statements  {found.statements} for {found.parties} party/parties",
        f"losses      {found.loss_quantity} container(s), {format_cents(found.loss_cents)}",
        f"late        {found.late_changes} movement(s) after a close",
        f"paid back   {format_cents(found.payout_cents)} in {found.payout_runs} run(s)",
        f"refundable  {format_cents(found.refundable_cents)} at the period end",
        f"over cap    {found.overrides} issue(s) let past a cap",
        f"corrected   {found.reversals} movement(s) reversed",
    ]
    if found.by_kind:
        lines.append("")
        lines.extend(
            table(
                ("KIND", "MOVEMENTS"),
                [(kind, str(total)) for kind, total in found.by_kind.items()],
            )
        )
    if out_path is not None:
        target = Path(out_path)
        target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        lines.append("")
        lines.append(f"wrote {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("corrections")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.option("--party", "party_reference", default=None, help="Only this party's corrections.")
@click.option(
    "--min",
    "min_text",
    default=None,
    help="Only the corrections of at least this amount, either way.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def corrections_report(
    context: AppContext,
    from_text: str,
    to_text: str,
    party_reference: str | None,
    min_text: str | None,
    out_path: str | None,
) -> None:
    """Every deposit correction in a period, with the receipt it cancels."""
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
    party = None if party_reference is None else require_party(connection, party_reference)
    found = settlements.corrections_in(
        connection,
        period_start=period_start,
        period_end=period_end,
        party_id=None if party is None else party.id,
    )
    if min_text is not None:
        floor = abs(parse_cents(min_text, field="min"))
        found = [item for item in found if abs(item.amount_cents) >= floor]
    rows = [
        (
            item.occurred_on.isoformat(),
            require_party(connection, item.party_id).code,
            format_cents(item.amount_cents),
            item.reverses_settlement_id or "",
            item.note or "",
        )
        for item in found
    ]
    lines = list(table(("DATE", "PARTY", "AMOUNT", "CORRECTS", "REASON"), rows))
    if not rows:
        lines.append("no deposit correction was written in that period")
    total = sum(item.amount_cents for item in found)
    lines.append("")
    lines.append(f"{len(found)} correction(s), {format_cents(total)} in total")
    payload: dict[str, object] = {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "corrections": [
            {
                "settlement_id": item.id,
                "party_id": item.party_id,
                "amount_cents": item.amount_cents,
                "occurred_on": item.occurred_on.isoformat(),
                "reverses_settlement_id": item.reverses_settlement_id,
                "reason": item.note,
            }
            for item in found
        ],
        "count": len(found),
        "total_cents": total,
    }
    if out_path is not None:
        write_csv(
            out_path,
            headers=("date", "party", "amount", "corrects", "reason"),
            rows=rows,
        )
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("settlements")
@click.option("--from", "from_text", required=True, help="First day of the period.")
@click.option("--to", "to_text", required=True, help="Last day of the period.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.option(
    "--corrections",
    "corrections_only",
    is_flag=True,
    help="Only the parties whose cash movement included a correction.",
)
@click.pass_obj
def settlements_report(
    context: AppContext,
    from_text: str,
    to_text: str,
    out_path: str | None,
    corrections_only: bool,
) -> None:
    """Deposit money collected and handed back in a period, per party."""
    period_start = day_or_today(context, from_text, field="from")
    period_end = day_or_today(context, to_text, field="to")
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="input.bad_period",
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
        )
    found = settlements.period_totals(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    corrected = settlements.period_corrections(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    if corrections_only:
        found = [row for row in found if corrected.get(row[1], 0) != 0]
    collected = sum(row[2] for row in found)
    refunded = sum(row[3] for row in found)
    corrections = sum(corrected.get(row[1], 0) for row in found)
    rows = [
        (
            code,
            format_cents(taken),
            format_cents(given),
            format_cents(taken - given),
            format_cents(corrected.get(party_id, 0)),
        )
        for code, party_id, taken, given in found
    ]
    lines = list(table(("PARTY", "COLLECTED", "REFUNDED", "NET", "CORRECTIONS"), rows))
    if not rows:
        lines.append(
            "no party had a correction in that period"
            if corrections_only
            else "no deposit money moved in that period"
        )
    lines.append("")
    lines.append(
        f"collected {format_cents(collected)}, refunded {format_cents(refunded)}, "
        f"net {format_cents(collected - refunded)}"
    )
    if corrections:
        lines.append(
            f"of which {format_cents(corrections)} was corrections of wrong entries, "
            "not cash handed back"
        )
    payload: dict[str, object] = {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "parties": [
            {
                "party_code": code,
                "party_id": party_id,
                "collected_cents": taken,
                "refunded_cents": given,
                "net_cents": taken - given,
                "corrections_cents": corrected.get(party_id, 0),
            }
            for code, party_id, taken, given in found
        ],
        "collected_cents": collected,
        "refunded_cents": refunded,
        "net_cents": collected - refunded,
        "corrections_cents": corrections,
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "collected", "refunded", "net", "corrections"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _promises_by_day(
    context: AppContext,
    *,
    found: list[promise_outcomes.PromiseOutcome],
    overall: promise_outcomes.PromiseOutcome,
    out_path: str | None,
    period_start: date,
    period_end: date,
) -> None:
    """The promises for the period read by pickup day instead of by party."""
    days = promise_outcomes.by_day(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    rows = [
        (
            item.day.isoformat(),
            str(item.promised),
            str(item.kept),
            str(item.broken),
            str(item.dropped),
            str(item.still_open),
            f"{item.kept_share:.1f}%",
        )
        for item in days
    ]
    lines = list(table(("DAY", "PROMISED", "KEPT", "BROKEN", "DROPPED", "OPEN", "KEPT %"), rows))
    if not rows:
        lines.append("no promises were made for those pickup days")
    else:
        lines.append("")
        lines.append(
            f"{overall.promised} promised over {len(days)} pickup day(s), {overall.kept} kept, "
            f"{overall.broken} broken ({overall.kept_share:.1f}% kept of those settled)"
        )
    payload: dict[str, object] = {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "by_day": [item.payload() for item in days],
        "total": overall.payload(),
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("day", "promised", "kept", "broken", "dropped", "open", "kept_share"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("promises")
@click.option("--from", "from_text", required=True, help="First pickup day of the period.")
@click.option("--to", "to_text", required=True, help="Last pickup day of the period.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.option("--by-day", "by_day", is_flag=True, help="Read the promises by pickup day.")
@click.pass_obj
def promises_report(
    context: AppContext, from_text: str, to_text: str, out_path: str | None, by_day: bool
) -> None:
    """Promises made for a period, and how many were kept."""
    period_start = day_or_today(context, from_text, field="from")
    period_end = day_or_today(context, to_text, field="to")
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="input.bad_period",
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
        )
    found = promise_outcomes.outcomes(
        context.database.connection, period_start=period_start, period_end=period_end
    )
    overall = promise_outcomes.totals(found)
    if by_day:
        _promises_by_day(
            context,
            found=found,
            overall=overall,
            out_path=out_path,
            period_start=period_start,
            period_end=period_end,
        )
        return
    rows = [
        (
            item.party_code,
            str(item.promised),
            str(item.kept),
            str(item.broken),
            str(item.dropped),
            str(item.still_open),
            f"{item.kept_share:.1f}%",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "PROMISED", "KEPT", "BROKEN", "DROPPED", "OPEN", "KEPT %"), rows))
    if not rows:
        lines.append("no promises were made for those pickup days")
    else:
        lines.append("")
        lines.append(
            f"{overall.promised} promised, {overall.kept} kept, {overall.broken} broken, "
            f"{overall.dropped} dropped, {overall.still_open} open "
            f"({overall.kept_share:.1f}% kept of those settled)"
        )
    payload: dict[str, object] = {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "parties": [item.payload() for item in found],
        "total": overall.payload(),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "party",
                "promised",
                "kept",
                "broken",
                "dropped",
                "open",
                "kept_share",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(
        Report(payload=payload, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
