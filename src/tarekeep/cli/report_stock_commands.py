"""The stock-side reports: the trail, the cap headroom and the ageing of deposit.

These read what the containers themselves say - who signed for what, how much room a
capped customer has left, and how old the deposit behind them is.
"""

from __future__ import annotations

import sys
from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain import ageing, audit
from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.parties import list_parties, require_party
from tarekeep.domain.party_limits import limits_in_force
from tarekeep.money import format_cents


@reports.command("trail")
@click.option("--entity-type", "entity_type", default=None, help="Only this kind of record.")
@click.option("--entity", "entity_id", default=None, help="Only this record, by id.")
@click.option("--actor", "actor_name", default=None, help="Only this signer, by name.")
@click.option("--action", "action_prefix", default=None, help="Only actions starting with this.")
@click.option("--since", "since_text", default=None, help="First day to read.")
@click.option("--until", "until_text", default=None, help="Last day to read.")
@click.option("--limit", "limit", type=int, default=200, show_default=True, help="How many events.")
@click.option(
    "--by-actor",
    "by_actor",
    is_flag=True,
    help="Count the signed changes per person instead of listing them.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def trail(
    context: AppContext,
    entity_type: str | None,
    entity_id: str | None,
    actor_name: str | None,
    action_prefix: str | None,
    since_text: str | None,
    until_text: str | None,
    limit: int,
    by_actor: bool,
    out_path: str | None,
) -> None:
    """The signed record, narrowed to one record, one signer, one kind of change."""
    connection = context.database.connection
    since = None if since_text is None else day_or_today(context, since_text, field="since")
    until = None if until_text is None else day_or_today(context, until_text, field="until")
    if by_actor:
        counted = audit.trail_by_actor(
            connection, since=since, until=until, entity_type=entity_type
        )
        actor_rows = [(name, str(events)) for name, events in counted]
        lines = list(table(("SIGNED BY", "CHANGES"), actor_rows))
        if not actor_rows:
            lines.append("nothing on the record matches that")
        payload = {
            "by": "actor",
            "count": len(actor_rows),
            "actors": [{"signed_by": name, "events": events} for name, events in counted],
        }
        if out_path is not None:
            target = write_csv(out_path, headers=("signed_by", "events"), rows=actor_rows)
            payload["written"] = str(target)
            lines.append(f"wrote {len(actor_rows)} row(s) to {target}")
        emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
        return
    found = audit.trail(
        connection,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_name=actor_name,
        action_prefix=action_prefix,
        since=since,
        until=until,
        limit=limit,
    )
    rows = [
        (
            event.at.isoformat(),
            event.action,
            f"{event.entity_type}:{event.entity_id}",
            event.actor_id,
        )
        for event in found
    ]
    lines = list(table(("AT", "ACTION", "ENTITY", "ACTOR"), rows))
    if not rows:
        lines.append("nothing on the record matches that")
    payload = {
        "count": len(rows),
        "limit": limit,
        "events": [event.payload() for event in found],
    }
    if out_path is not None:
        target = write_csv(out_path, headers=("at", "action", "entity", "actor_id"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("headroom")
@click.option(
    "--as-of",
    "as_of_text",
    default=None,
    help="The day to read; today by default. A past day reads the cap it had then.",
)
@click.option("--over", "over_only", is_flag=True, help="Only the parties already past their cap.")
@click.option(
    "--full",
    "no_room",
    is_flag=True,
    help="Only the parties with no room left under the cap.",
)
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def headroom(
    context: AppContext,
    as_of_text: str | None,
    over_only: bool,
    no_room: bool,
    tag: str | None,
    out_path: str | None,
) -> None:
    """How much deposit each capped party may still take on."""
    connection = context.database.connection
    on = day_or_today(context, as_of_text, field="as-of")
    caps = limits_in_force(connection, on=on)
    held_by_party: dict[str, int] = {}
    for (party_id, _), (_, value) in liability_as_of(connection, on=on).items():
        held_by_party[party_id] = held_by_party.get(party_id, 0) + value
    rows = []
    entries = []
    for party in list_parties(connection, tag=tag):
        cap = caps.get(party.id)
        if cap is None:
            continue
        limit_cents, since = cap
        if limit_cents is None:
            continue
        held = held_by_party.get(party.id, 0)
        if over_only and held <= limit_cents:
            continue
        if no_room and held < limit_cents:
            continue
        rows.append(
            (
                party.code,
                format_cents(held),
                format_cents(limit_cents),
                format_cents(limit_cents - held),
                since.isoformat(),
            )
        )
        entries.append(
            {
                "code": party.code,
                "exposure": format_cents(held),
                "limit": format_cents(limit_cents),
                "headroom": format_cents(limit_cents - held),
                "exposure_cents": held,
                "limit_cents": limit_cents,
                "over": held > limit_cents,
                "since": since.isoformat(),
            }
        )
    lines = list(table(("CODE", "EXPOSURE", "LIMIT", "HEADROOM", "SINCE"), rows))
    if not rows:
        if over_only:
            lines.append("no party is over its cap")
        elif no_room:
            lines.append("every capped party still has room")
        else:
            lines.append("no party carries a cap")
    payload = {"as_of": on.isoformat(), "parties": entries, "count": len(rows)}
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("code", "exposure", "limit", "headroom", "since"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


@reports.command("ageing")
@click.option("--as-of", "as_of_text", default=None, help="Date to age against; today by default.")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--out", "out_path", default=None, help="Write the buckets to this CSV file.")
@click.option(
    "--by",
    "by",
    type=click.Choice(["bucket", "party", "type"]),
    default="bucket",
    show_default=True,
    help="Show the buckets, or the same ageing per party or per container type.",
)
@click.pass_obj
def ageing_report(
    context: AppContext,
    as_of_text: str | None,
    party_reference: str | None,
    out_path: str | None,
    by: str,
) -> None:
    """Deposit value by how long it has been outstanding."""
    connection = context.database.connection
    as_of = day_or_today(context, as_of_text)
    if by != "bucket":
        _ageing_by(context, as_of=as_of, by=by, out_path=out_path)
        return
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    found = ageing.rows(connection, as_of=as_of, party_id=party_id)
    values = ageing.bucket_totals(found)
    quantities = ageing.quantity_totals(found)
    rows = [
        (label, str(quantities[label]), format_cents(values[label])) for label, _ in ageing.BUCKETS
    ]
    payload = {
        "as_of": as_of.isoformat(),
        "buckets": [
            {"bucket": label, "quantity": quantities[label], "value_cents": values[label]}
            for label, _ in ageing.BUCKETS
        ],
    }
    lines = list(table(("AGE (DAYS)", "QTY", "VALUE"), rows))
    if out_path is not None:
        target = write_csv(out_path, headers=("bucket", "quantity", "value"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


def _ageing_by(context: AppContext, *, as_of: date, by: str, out_path: str | None) -> None:
    """The same ageing cut by party or by type, one row per group."""
    connection = context.database.connection
    groups = (
        ageing.by_party(connection, as_of=as_of)
        if by == "party"
        else ageing.by_type(connection, as_of=as_of)
    )
    labels = [label for label, _ in ageing.BUCKETS]
    rows = [
        (
            group.code,
            group.name,
            *(format_cents(group.values[label]) for label in labels),
            format_cents(group.value_cents),
        )
        for group in groups
    ]
    payload = {
        "as_of": as_of.isoformat(),
        "by": by,
        "groups": [
            {
                "code": group.code,
                "name": group.name,
                "quantity": group.quantity,
                "value_cents": group.value_cents,
                "buckets": group.values,
            }
            for group in groups
        ],
    }
    lines = list(table(("CODE", "NAME", *labels, "TOTAL"), rows))
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("code", "name", *labels, "total"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
