"""Report commands: exposure, ageing, pool position and the write-off run."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.domain.container_types import list_types, require_type
from tarekeep.domain.holding_queries import (
    exposure_cents,
    liability_as_of,
    open_holdings,
    outstanding_by_type,
)
from tarekeep.domain.liability_trend import liability_trend
from tarekeep.domain.parties import list_parties, require_party
from tarekeep.domain.revaluation import revaluation as revalue_holding
from tarekeep.money import format_cents, parse_cents


@click.group()
def reports() -> None:
    """What the pool is worth and where it is."""


@reports.command("exposure")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--as-of", "as_of_text", default=None, help="Read a past day instead of today.")
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.option(
    "--by",
    "by",
    type=click.Choice(["party", "type"]),
    default="party",
    show_default=True,
    help="Group the liability by party or by container type.",
)
@click.pass_obj
def exposure(
    context: AppContext,
    party_reference: str | None,
    tag: str | None,
    type_reference: str | None,
    out_path: str | None,
    by: str,
    as_of_text: str | None,
) -> None:
    """Deposit value outstanding per party, at the rate each lot was charged."""
    connection = context.database.connection
    type_id = None if type_reference is None else require_type(connection, type_reference).id
    if as_of_text is not None:
        _exposure_on(context, as_of_text, party_reference, type_id, out_path)
        return
    if by == "type":
        _exposure_by_type(
            context,
            party_reference=party_reference,
            type_id=type_id,
            out_path=out_path,
        )
        return
    parties = (
        [require_party(connection, party_reference)]
        if party_reference is not None
        else list_parties(connection, tag=tag)
    )
    rows = []
    total = 0
    for party in parties:
        lots = [
            lot
            for lot in open_holdings(connection, party_id=party.id)
            if type_id is None or lot.type_id == type_id
        ]
        value = exposure_cents(connection, party_id=party.id, type_id=type_id)
        if not lots and party_reference is None:
            continue
        quantity = sum(lot.quantity_outstanding for lot in lots)
        total += value
        rows.append((party.code, party.name, str(quantity), format_cents(value)))
    payload = {
        "type": type_reference,
        "total_value_cents": total,
        "total_value": format_cents(total),
        "parties": [
            {"code": row[0], "name": row[1], "quantity": int(row[2]), "value": row[3]}
            for row in rows
        ],
    }
    lines = list(table(("CODE", "NAME", "QTY", "VALUE"), rows))
    lines.append(f"total {format_cents(total)}")
    if out_path is not None:
        target = write_csv(out_path, headers=("code", "name", "quantity", "value"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _exposure_on(
    context: AppContext,
    as_of_text: str,
    party_reference: str | None,
    type_id: str | None,
    out_path: str | None,
) -> None:
    """The exposure as it stood on a day: the same figure a closed month reported."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    parties = {party.id: party.code for party in list_parties(connection)}
    types = {container_type.id: container_type.code for container_type in list_types(connection)}
    rows = []
    total = 0
    for (party_id, held_type), (quantity, value) in sorted(
        liability_as_of(connection, on=on).items()
    ):
        if only_party is not None and party_id != only_party.id:
            continue
        if type_id is not None and held_type != type_id:
            continue
        total += value
        rows.append(
            (
                parties.get(party_id, party_id),
                types.get(held_type, held_type),
                str(quantity),
                format_cents(value),
            )
        )
    lines = list(table(("CODE", "TYPE", "QTY", "VALUE"), rows))
    if not rows:
        lines.append(f"nothing was out on {on.isoformat()}")
    lines.append(f"total {format_cents(total)} on {on.isoformat()}")
    payload = {
        "as_of": on.isoformat(),
        "total_value_cents": total,
        "total_value": format_cents(total),
        "parties": [
            {"code": code, "type": type_code, "quantity": int(quantity), "value": value}
            for code, type_code, quantity, value in rows
        ],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("code", "type", "quantity", "value"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _exposure_by_type(
    context: AppContext,
    *,
    party_reference: str | None,
    type_id: str | None,
    out_path: str | None,
) -> None:
    """The same liability cut by container type: what is tied up in what."""
    connection = context.database.connection
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    outstanding = outstanding_by_type(connection, party_id=party_id)
    rows = []
    total = 0
    for container_type in list_types(connection):
        if type_id is not None and container_type.id != type_id:
            continue
        quantity, value = outstanding.get(container_type.id, (0, 0))
        if not quantity:
            continue
        total += value
        rows.append((container_type.code, container_type.name, str(quantity), format_cents(value)))
    payload = {
        "by": "type",
        "total_value_cents": total,
        "total_value": format_cents(total),
        "types": [
            {"code": row[0], "name": row[1], "quantity": int(row[2]), "value": row[3]}
            for row in rows
        ],
    }
    lines = list(table(("CODE", "NAME", "QTY", "VALUE"), rows))
    lines.append(f"total {format_cents(total)}")
    if out_path is not None:
        target = write_csv(out_path, headers=("code", "name", "quantity", "value"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("liability")
@click.option(
    "--as-of",
    "as_of_text",
    default=None,
    help="The day to read; today by default. A past day is read as it stood then.",
)
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def liability(
    context: AppContext,
    as_of_text: str | None,
    party_reference: str | None,
    tag: str | None,
    out_path: str | None,
) -> None:
    """What the deposit owed on a day, per party and container type."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    only_party = None if party_reference is None else require_party(connection, party_reference)
    tagged = (
        {party.id for party in list_parties(connection, tag=tag)}
        if tag is not None and tag.strip()
        else None
    )
    totals = {
        key: value
        for key, value in liability_as_of(connection, on=on).items()
        if (only_party is None or key[0] == only_party.id) and (tagged is None or key[0] in tagged)
    }
    parties = {party.id: party.code for party in list_parties(connection)}
    types = {container_type.id: container_type.code for container_type in list_types(connection)}
    rows = [
        (
            parties.get(party_id, party_id),
            types.get(type_id, type_id),
            str(quantity),
            format_cents(value),
        )
        for (party_id, type_id), (quantity, value) in sorted(
            totals.items(),
            key=lambda item: (parties.get(item[0][0], ""), types.get(item[0][1], "")),
        )
    ]
    total = sum(value for _, value in totals.values())
    lines = list(table(("PARTY", "TYPE", "QTY", "VALUE"), rows))
    if not rows:
        lines.append(f"nothing was owed on {on.isoformat()}")
    lines.append(f"total {format_cents(total)} on {on.isoformat()}")
    payload = {
        "as_of": on.isoformat(),
        "total_value_cents": total,
        "total_value": format_cents(total),
        "rows": [
            {
                "party_code": parties.get(party_id, party_id),
                "type_code": types.get(type_id, type_id),
                "quantity": quantity,
                "value_cents": value,
            }
            for (party_id, type_id), (quantity, value) in sorted(totals.items())
        ],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("party", "type", "quantity", "value"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("revaluation")
@click.argument("type_reference")
@click.option("--rate", "rate_text", required=True, help="The deposit to try, e.g. 35.00.")
@click.option(
    "--as-of",
    "as_of_text",
    default=None,
    help="The day to value; today by default. A past day is read as it stood then.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def revaluation(
    context: AppContext,
    type_reference: str,
    rate_text: str,
    as_of_text: str | None,
    out_path: str | None,
) -> None:
    """What the outstanding holding of one type would be worth at another rate."""
    connection = context.database.connection
    container_type = require_type(connection, type_reference)
    new_rate_cents = parse_cents(rate_text, field="rate")
    on = day_or_today(context, as_of_text, field="as-of")
    holding = revalue_holding(
        connection, type_id=container_type.id, new_rate_cents=new_rate_cents, on=on
    )
    parties = {party.id: party.code for party in list_parties(connection)}
    rows = [
        (
            parties.get(line.party_id, line.party_id),
            str(line.quantity),
            format_cents(line.book_cents),
            format_cents(line.at_rate_cents),
            format_cents(line.delta_cents),
        )
        for line in sorted(holding.lines, key=lambda line: parties.get(line.party_id, ""))
    ]
    lines = list(table(("PARTY", "QTY", "ON THE BOOK", "AT THE NEW RATE", "MOVE"), rows))
    if not rows:
        lines.append(f"nothing of {container_type.code} was out on {on.isoformat()}")
    lines.append(
        f"{container_type.code} at {format_cents(new_rate_cents)} would move the book by "
        f"{format_cents(holding.delta_cents)} on {on.isoformat()}"
    )
    payload = {
        "type_code": container_type.code,
        "rate_cents": new_rate_cents,
        "rate": format_cents(new_rate_cents),
        "as_of": on.isoformat(),
        "quantity": holding.quantity,
        "book_cents": holding.book_cents,
        "book": format_cents(holding.book_cents),
        "at_rate_cents": holding.at_rate_cents,
        "at_rate": format_cents(holding.at_rate_cents),
        "delta_cents": holding.delta_cents,
        "delta": format_cents(holding.delta_cents),
        "rows": [
            {
                "party_code": parties.get(line.party_id, line.party_id),
                "quantity": line.quantity,
                "book_cents": line.book_cents,
                "at_rate_cents": line.at_rate_cents,
                "delta_cents": line.delta_cents,
            }
            for line in sorted(holding.lines, key=lambda line: parties.get(line.party_id, ""))
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "quantity", "book_value", "value_at_rate", "move"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("trend")
@click.option(
    "--months", type=int, default=6, show_default=True, help="How many month ends to read."
)
@click.option("--type", "type_reference", default=None, help="Only one container type.")
@click.option("--as-of", "as_of_text", default=None, help="The last day to read; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def trend(
    context: AppContext,
    months: int,
    type_reference: str | None,
    as_of_text: str | None,
    out_path: str | None,
) -> None:
    """What the deposit owed at the end of each of the last months."""
    connection = context.database.connection
    type_id = None if type_reference is None else require_type(connection, type_reference).id
    on = day_or_today(context, as_of_text, field="as-of")
    reading = liability_trend(connection, upto=on, months=months, type_id=type_id)
    previous: int | None = None
    rows = []
    for point in reading.points:
        change = "" if previous is None else format_cents(point.value_cents - previous)
        rows.append(
            (
                point.on.isoformat(),
                str(point.quantity),
                format_cents(point.value_cents),
                change,
            )
        )
        previous = point.value_cents
    lines = list(table(("MONTH END", "QTY", "VALUE", "CHANGE"), rows))
    if not rows:
        lines.append("nothing to read")
    lines.append(f"moved {format_cents(reading.change_cents)} over {len(rows)} month end(s)")
    payload = {
        "as_of": on.isoformat(),
        "months": months,
        "type_code": None if type_reference is None else type_reference,
        "change_cents": reading.change_cents,
        "change": format_cents(reading.change_cents),
        "points": [
            {
                "on": point.on.isoformat(),
                "quantity": point.quantity,
                "value_cents": point.value_cents,
                "value": format_cents(point.value_cents),
            }
            for point in reading.points
        ],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("month_end", "quantity", "value", "change"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
