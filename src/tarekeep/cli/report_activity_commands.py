"""Movement traffic over a period, read by day, by actor and by kind."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain import activity, settlements
from tarekeep.domain.parties import require_party
from tarekeep.money import format_cents


@reports.command("activity")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option(
    "--until", "until_text", default=None, help="Last day of the period; today by default."
)
@click.option("--party", "party_reference", default=None, help="Only one party's traffic.")
@click.option("--out", "out_path", default=None, help="Write the day rows to this CSV file.")
@click.pass_obj
def activity_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    party_reference: str | None,
    out_path: str | None,
) -> None:
    """Movement traffic over a period, by day, actor and movement kind."""
    connection = context.database.connection
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text)
    party_id = None if party_reference is None else require_party(connection, party_reference).id
    found = activity.activity(connection, since=since, until=until, party_id=party_id)
    payload = {
        "since": found.since.isoformat(),
        "until": found.until.isoformat(),
        "movements": found.movements,
        "quantity": found.quantity,
        "corrections": found.corrections,
        "overrides": found.overrides,
        "clean_movements": found.clean_movements,
        "by_day": [
            {"day": day.day.isoformat(), "movements": day.movements, "quantity": day.quantity}
            for day in found.by_day
        ],
        "by_actor": [
            {
                "actor_id": actor.actor_id,
                "actor_name": actor.actor_name,
                "movements": actor.movements,
                "quantity": actor.quantity,
            }
            for actor in found.by_actor
        ],
        "by_kind": found.by_kind,
    }
    day_rows = [
        (day.day.isoformat(), str(day.movements), str(day.quantity)) for day in found.by_day
    ]
    lines = list(table(("DAY", "MOVEMENTS", "QUANTITY"), day_rows))
    lines.append("")
    lines.extend(
        table(
            ("ACTOR", "MOVEMENTS", "QUANTITY"),
            [
                (actor.actor_name, str(actor.movements), str(actor.quantity))
                for actor in found.by_actor
            ],
        )
    )
    lines.append("")
    lines.extend(
        table(
            ("KIND", "MOVEMENTS"),
            [(kind, str(total)) for kind, total in found.by_kind.items()],
        )
    )
    if out_path is not None:
        target = write_csv(out_path, headers=("day", "movements", "quantity"), rows=day_rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(day_rows)} row(s) to {target}")
    lines.append("")
    lines.append(f"total    {found.movements} movements, {found.quantity} containers")
    lines.append(
        f"of which {found.corrections} correction(s) and {found.overrides} issue(s) let past "
        f"a cap, leaving {found.clean_movements} clean movement(s)"
    )
    # The money moved with the containers, so the period answers for it too. The
    # per-party totals come from the settlement module, which owns that arithmetic.
    cash = settlements.period_totals(connection, period_start=since, period_end=until)
    if party_id is not None:
        cash = [row for row in cash if row[1] == party_id]
    collected = sum(row[2] for row in cash)
    refunded = sum(row[3] for row in cash)
    payload["cash_collected_cents"] = collected
    payload["cash_refunded_cents"] = refunded
    payload["cash_net_cents"] = collected - refunded
    payload["cash_by_party"] = [
        {
            "party_code": code,
            "collected_cents": taken,
            "refunded_cents": given_back,
        }
        for code, _, taken, given_back in cash
    ]
    lines.append(
        f"cash     {format_cents(collected)} collected, {format_cents(refunded)} refunded, "
        f"{format_cents(collected - refunded)} net over {len(cash)} party(ies)"
    )
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


registered = True
