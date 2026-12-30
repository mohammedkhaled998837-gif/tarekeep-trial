"""The money reports: cash held, refunds owed and payables by age.

These answer the question an operator asks about the deposit itself rather than the
stock: how much of a customer's money is on the books, how long it has been there,
and how much of it is ready to go back.
"""

from __future__ import annotations

import sys
from datetime import timedelta

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.cash_trend import cash_trend
from tarekeep.domain.parties import list_parties, require_party
from tarekeep.domain.payables import payables as aged_refunds
from tarekeep.domain.refunds import refunds as refundable_cash
from tarekeep.domain.takings import takings_by_method
from tarekeep.money import format_cents, parse_cents


@reports.command("cash")
@click.option(
    "--months", type=int, default=6, show_default=True, help="How many month ends to read."
)
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--as-of", "as_of_text", default=None, help="The last day to read; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def cash(
    context: AppContext,
    months: int,
    party_reference: str | None,
    as_of_text: str | None,
    out_path: str | None,
) -> None:
    """Deposit cash held against deposit owed, at each of the last month ends."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    reading = cash_trend(
        connection,
        upto=on,
        months=months,
        party_id=None if only_party is None else only_party.id,
    )
    rows = [
        (
            point.on.isoformat(),
            format_cents(point.held_cents),
            format_cents(point.owed_cents),
            format_cents(point.difference_cents),
        )
        for point in reading.points
    ]
    lines = list(table(("MONTH END", "CASH HELD", "DEPOSIT OWED", "GAP"), rows))
    if not rows:
        lines.append("nothing to read")
    latest = reading.last
    if latest is not None:
        lines.append(
            f"{format_cents(latest.difference_cents)} unexplained on {latest.on.isoformat()}"
        )
    payload = {
        "as_of": on.isoformat(),
        "months": months,
        "moved_cents": reading.moved_cents,
        "points": [
            {
                "on": point.on.isoformat(),
                "held_cents": point.held_cents,
                "owed_cents": point.owed_cents,
                "difference_cents": point.difference_cents,
                "held": format_cents(point.held_cents),
                "owed": format_cents(point.owed_cents),
                "difference": format_cents(point.difference_cents),
            }
            for point in reading.points
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month_end", "cash_held", "deposit_owed", "gap"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _contact(party: object) -> str:
    """The number or address the depot uses, in one cell."""
    phone = getattr(party, "phone", None)
    email = getattr(party, "email", None)
    return " / ".join(value for value in (phone, email) if value) or "-"


@reports.command("takings")
@click.option(
    "--since",
    "since_text",
    default=None,
    help="First day to read; a week back by default.",
)
@click.option("--until", "until_text", default=None, help="Last day to read; today by default.")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def takings(
    context: AppContext,
    since_text: str | None,
    until_text: str | None,
    party_reference: str | None,
    tag: str | None,
    out_path: str | None,
) -> None:
    """Deposit money in and out over a stretch of days, split by how it moved."""
    connection = context.database.connection
    until = day_or_today(context, until_text, field="until")
    since = (
        until - timedelta(days=7)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    only_party = None if party_reference is None else require_party(connection, party_reference)
    reading = takings_by_method(
        connection,
        since=since,
        until=until,
        party_id=None if only_party is None else only_party.id,
        tag=tag,
    )
    rows = [
        (
            entry.method,
            format_cents(entry.collected_cents),
            format_cents(entry.refunded_cents),
            format_cents(entry.net_cents),
            str(entry.count),
        )
        for entry in reading.rows
    ]
    lines = list(table(("METHOD", "COLLECTED", "REFUNDED", "NET", "RECEIPTS"), rows))
    if not rows:
        lines.append(f"no deposit money moved between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{format_cents(reading.net_cents)} net over {since.isoformat()}..{until.isoformat()}"
        )
    payload = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "net_cents": reading.net_cents,
        "net": format_cents(reading.net_cents),
        "rows": [
            {
                "method": entry.method,
                "collected_cents": entry.collected_cents,
                "refunded_cents": entry.refunded_cents,
                "net_cents": entry.net_cents,
                "count": entry.count,
            }
            for entry in reading.rows
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("method", "collected", "refunded", "net", "receipts"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("refunds")
@click.option(
    "--min",
    "min_text",
    default="0.00",
    show_default=True,
    help="Only the parties owed at least this much.",
)
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--as-of", "as_of_text", default=None, help="The day to read; today by default.")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only money that has been waiting at least this many days.",
)
@click.option(
    "--unreachable",
    "unreachable",
    is_flag=True,
    help="Only the parties with no phone and no email on file.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def refunds(
    context: AppContext,
    min_text: str,
    party_reference: str | None,
    tag: str | None,
    as_of_text: str | None,
    over_days: int | None,
    unreachable: bool,
    out_path: str | None,
) -> None:
    """Who has paid more than their deposit, and how long that money has been held."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    min_cents = parse_cents(min_text, field="min")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    payout = refundable_cash(
        connection,
        on=on,
        min_cents=min_cents,
        party_id=None if only_party is None else only_party.id,
        tag=tag,
    )
    parties = {party.code: party for party in list_parties(connection)}
    waiting = [
        line
        for line in payout.lines
        if (over_days is None or (line.age_days(on) or 0) >= over_days)
        and (not unreachable or not _contact(parties.get(line.party_code)).strip("- "))
    ]
    rows = [
        (
            line.party_code,
            format_cents(line.refundable_cents),
            "-" if line.since is None else line.since.isoformat(),
            "-" if line.age_days(on) is None else str(line.age_days(on)),
            _contact(parties.get(line.party_code)),
        )
        for line in waiting
    ]
    lines = list(table(("CODE", "REFUNDABLE", "OLDEST PAYMENT", "DAYS", "CONTACT"), rows))
    if not rows:
        lines.append("nothing to hand back")
    lines.append(f"{format_cents(payout.total_cents)} refundable on {on.isoformat()}")
    payload = {
        "as_of": on.isoformat(),
        "total_cents": payout.total_cents,
        "total": format_cents(payout.total_cents),
        "over_days": over_days,
        "rows": [
            {
                "party_code": line.party_code,
                "contact": _contact(parties.get(line.party_code)),
                "refundable_cents": line.refundable_cents,
                "refundable": format_cents(line.refundable_cents),
                "since": None if line.since is None else line.since.isoformat(),
                "days": line.age_days(on),
            }
            for line in waiting
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("code", "refundable", "oldest_payment", "days", "contact"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("payables")
@click.option(
    "--min",
    "min_text",
    default="0.00",
    show_default=True,
    help="Only the parties owed at least this much.",
)
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--as-of", "as_of_text", default=None, help="The day to read; today by default.")
@click.option(
    "--unreachable",
    "unreachable",
    is_flag=True,
    help="Only the parties with no phone and no email on file.",
)
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def payables(
    context: AppContext,
    min_text: str,
    party_reference: str | None,
    tag: str | None,
    as_of_text: str | None,
    unreachable: bool,
    out_path: str | None,
) -> None:
    """Refundable deposit by how long it has been waiting to go back."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    min_cents = parse_cents(min_text, field="min")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    aged = aged_refunds(
        connection,
        on=on,
        min_cents=min_cents,
        party_id=None if only_party is None else only_party.id,
        tag=tag,
    )
    reachable = {party.code: party for party in list_parties(connection)}
    if unreachable:
        kept = tuple(
            line for line in aged.lines if not _contact(reachable.get(line.party_code)).strip("- ")
        )
        aged = type(aged)(on=aged.on, lines=kept)
    rows = [
        (
            line.party_code,
            format_cents(line.refundable_cents),
            "-" if line.since is None else line.since.isoformat(),
            "-" if line.age_days is None else str(line.age_days),
            line.bucket,
        )
        for line in aged.lines
    ]
    lines = list(table(("CODE", "REFUNDABLE", "OLDEST PAYMENT", "DAYS", "BUCKET"), rows))
    if not rows:
        lines.append("nothing to hand back")
    for label, total in aged.buckets.items():
        if total:
            lines.append(f"{label:<8} {format_cents(total)}")
    oldest = aged.oldest
    if oldest is not None:
        lines.append(f"oldest: {oldest.party_code} waiting {oldest.age_days} day(s)")
    lines.append(f"{format_cents(aged.total_cents)} waiting on {on.isoformat()}")
    payload = {
        "as_of": on.isoformat(),
        "total_cents": aged.total_cents,
        "total": format_cents(aged.total_cents),
        "buckets": [
            {"bucket": label, "cents": cents, "value": format_cents(cents)}
            for label, cents in aged.buckets.items()
        ],
        "oldest": None
        if oldest is None
        else {"party_code": oldest.party_code, "days": oldest.age_days},
        "rows": [
            {
                "party_code": line.party_code,
                "refundable_cents": line.refundable_cents,
                "refundable": format_cents(line.refundable_cents),
                "since": None if line.since is None else line.since.isoformat(),
                "days": line.age_days,
                "bucket": line.bucket,
            }
            for line in aged.lines
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("code", "refundable", "oldest_payment", "days", "bucket"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
