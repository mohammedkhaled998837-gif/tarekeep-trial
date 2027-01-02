"""Where the pool stands: one screen, the pool itself, and the two halves of a deposit.

These answer "what do we hold and what do we owe" as opposed to "what happened".
They share the ``reports`` group, so the command line does not change.
"""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import emit_lines
from tarekeep.domain import (
    overview,
)
from tarekeep.domain.container_types import list_types
from tarekeep.domain.containers import state_counts
from tarekeep.domain.pool_balances import balance_at, balances
from tarekeep.domain.pooled_quarantine import Inspection, inspection_stock
from tarekeep.domain.reconciliation import reconcile
from tarekeep.money import format_cents, parse_cents
from tarekeep.spec.enums import Tracking


@reports.command("overview")
@click.option("--as-of", "as_of_text", default=None, help="Date to read against; today by default.")
@click.pass_obj
def overview_report(context: AppContext, as_of_text: str | None) -> None:
    """One screen: what the pool holds, and what wants attention today."""
    as_of = day_or_today(context, as_of_text)
    found = overview.overview(context.database.connection, as_of=as_of)
    lines = [
        f"as of              {found.as_of}",
        f"deposit value      {format_cents(found.exposure_cents)}",
        f"containers         {sum(found.containers.values())} "
        f"({', '.join(f'{state} {total}' for state, total in sorted(found.containers.items()))})",
        f"past {found.aged_loss_days} days       {found.aged_quantity} container(s), "
        f"{format_cents(found.aged_value_cents)}",
        f"open counts        {found.open_counts}",
        f"stale statements   {found.stale_statements}",
        f"late changes       {found.late_changes}",
        f"closed periods     {found.closed_periods}",
        f"cash less deposit  {format_cents(found.reconciliation_difference_cents)} "
        f"({found.reconciliation_parties_out} party(ies) out)",
        f"refundable         {format_cents(found.refundable_cents)}",
        f"paid back today    {format_cents(found.refunds_paid_cents)}",
        f"corrected today    {found.corrections} movement(s), "
        f"{found.overrides} issue(s) let past a cap",
    ]
    if found.attention:
        lines.append("")
        lines.extend(f"attention  {item}" for item in found.attention)
    else:
        lines.append("")
        lines.append("nothing needs attention")
    emit(
        Report(payload=found.payload(), lines=tuple(lines)), as_json=context.as_json, out=sys.stdout
    )


@reports.command("pool")
@click.option("--out", "out_path", default=None, help="Write the positions to this CSV file.")
@click.pass_obj
def pool(context: AppContext, out_path: str | None) -> None:
    """Where every container is: serial states and pooled balances."""
    connection = context.database.connection
    counts = state_counts(connection)
    rows = [(state, str(total)) for state, total in sorted(counts.items())]
    lines = list(table(("SERIAL STATE", "COUNT"), rows))
    payload: dict[str, object] = {"states": counts}
    pooled: dict[str, dict[str, int]] = {}
    inspection = inspection_stock(connection, on=context.clock.now().date())
    roles = dict(connection.execute("SELECT id,role FROM parties"))
    for container_type in list_types(connection, include_inactive=True):
        if container_type.tracking is not Tracking.POOLED:
            continue
        on_site = balance_at(connection, type_id=container_type.id, party_id=None)
        held = balances(connection, type_id=container_type.id)
        customers = sum(q for p, q in held if roles.get(p) == "customer")
        carriers = sum(q for p, q in held if roles.get(p) == "carrier")
        outside = sum(q for p, q in held if p is not None)
        waiting = inspection.get(container_type.id, Inspection()).waiting
        values = {
            "on_site": on_site,
            "with_customers": customers,
            "with_carriers": carriers,
            "quarantine": waiting,
        }
        if outside != customers + carriers:
            values["with_depots"] = outside - customers - carriers
        values["total"] = on_site + outside + waiting
        # A retired type stays on the page for as long as there is stock of it to find.
        if not (container_type.active or values["total"]):
            continue
        pooled[container_type.code] = {**values, "with_parties": outside}
        for label, qty in values.items():
            rows.append((f"{container_type.code} {label.replace('_', ' ')}", str(qty)))
    payload["pooled"] = pooled
    if pooled:
        labels = {
            "on_site": "YARD",
            "with_customers": "CUSTOMERS",
            "with_carriers": "CARRIERS",
            "quarantine": "QUARANTINE",
        }
        if any("with_depots" in item for item in pooled.values()):
            labels["with_depots"] = "OTHER DEPOTS"
        labels["total"] = "OWNED"
        positions = [
            (code, *(str(item.get(k, 0)) for k in labels)) for code, item in pooled.items()
        ]
        lines.extend(table(("POOLED", *labels.values()), positions))
    if out_path is not None:
        target = write_csv(out_path, headers=("position", "count"), rows=rows)
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit_lines(context, payload, lines)


@reports.command("reconciliation")
@click.option("--party", "party_reference", default=None, help="Only one party.")
@click.option("--tag", "tag", default=None, help="Only the customers carrying this label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.option(
    "--only-differences",
    "only_differences",
    is_flag=True,
    help="Hide the parties whose cash and stock already agree.",
)
@click.option(
    "--refunds-due",
    "refunds_due",
    is_flag=True,
    help="Only the parties holding cash with no stock left: money to hand back.",
)
@click.option("--as-of", "as_of_text", default=None, help="Read a past day instead of today.")
@click.option(
    "--min-difference",
    "min_difference_text",
    default=None,
    help="Only the parties whose gap is at least this big, either way.",
)
@click.pass_obj
def reconciliation_command(
    context: AppContext,
    party_reference: str | None,
    tag: str | None,
    out_path: str | None,
    only_differences: bool,
    refunds_due: bool,
    as_of_text: str | None,
    min_difference_text: str | None,
) -> None:
    """Cash held against deposit owed, per party, and the gap between them."""
    on = None if as_of_text is None else day_or_today(context, as_of_text, field="as-of")
    floor = (
        None
        if min_difference_text is None
        else abs(parse_cents(min_difference_text, field="min-difference"))
    )
    found = reconcile(
        context.database.connection,
        only_differences=only_differences,
        refunds_due=refunds_due,
        party_reference=party_reference,
        tag=tag,
        on=on,
        min_difference_cents=floor,
    )
    rows = [
        (
            row.party_code,
            row.party_name,
            format_cents(row.held_cents),
            format_cents(row.forfeited_cents),
            format_cents(row.owed_cents),
            format_cents(row.difference_cents),
        )
        for row in found.rows
    ]
    payload = {
        "as_of": None if on is None else on.isoformat(),
        "held_cents": found.held_cents,
        "forfeited_cents": found.forfeited_cents,
        "owed_cents": found.owed_cents,
        "difference_cents": found.difference_cents,
        "balanced": found.balanced,
        "parties_out": found.parties_out,
        "parties": [
            {
                "code": row.party_code,
                "name": row.party_name,
                "held_cents": row.held_cents,
                "forfeited_cents": row.forfeited_cents,
                "owed_cents": row.owed_cents,
                "difference_cents": row.difference_cents,
            }
            for row in found.rows
        ],
    }
    lines = list(table(("CODE", "NAME", "HELD", "FORFEITED", "OWED", "DIFFERENCE"), rows))
    lines.append(
        f"total held {format_cents(found.held_cents)}, owed {format_cents(found.owed_cents)}, "
        f"difference {format_cents(found.difference_cents)}"
    )
    lines.append(f"forfeited {format_cents(found.forfeited_cents)}")
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("code", "name", "held", "forfeited", "owed", "difference"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    lines.append(f"{found.parties_out} party(ies) out of balance")
    if found.balanced:
        lines.append("the two halves agree")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)


registered = True
