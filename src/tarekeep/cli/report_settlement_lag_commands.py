"""How long after a statement the money behind it arrives."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.settlement_lag import payment_lags
from tarekeep.money import format_cents


@reports.command("settlement-lag")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def settlement_lag_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements issued in the period, the slowest payment behind them first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = payment_lags(context.database.connection, since=since, until=until)
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.issued_on.isoformat(),
            item.paid_on.isoformat() if item.paid_on is not None else "-",
            format_cents(item.closing_cents),
            str(item.days) if item.days is not None else "-",
        )
        for item in found
    ]
    lines = list(table(("STATEMENT", "PARTY", "NAME", "ISSUED", "PAID", "CLOSING", "DAYS"), rows))
    if not rows:
        lines.append(f"no statement was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        paid = [item for item in found if item.days is not None]
        unpaid = len(found) - len(paid)
        lines.append("")
        if paid:
            average = sum(item.days or 0 for item in paid) / len(paid)
            lines.append(
                f"{len(found)} statement(s), {paid[0].days} day(s) the slowest payment, "
                f"{average:.1f} on average, {unpaid} still unpaid"
            )
        else:
            lines.append(f"{len(found)} statement(s) issued, none of them paid yet")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "slowest_days": found[0].days if found and found[0].days is not None else None,
        "unpaid": len([item for item in found if item.days is None]),
        "statements": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "statement",
                "party",
                "name",
                "issued_on",
                "paid_on",
                "closing_cents",
                "days",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
