"""How much of what a customer takes actually comes back."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.party_return_rate import party_return_rates


@reports.command("party-return-rate")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def party_return_rate_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Containers back for every hundred issued, per customer, the weakest rate first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = party_return_rates(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.issued),
            str(item.returned),
            str(item.kept),
            f"{item.rate:.1f}",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "ISSUED", "RETURNED", "KEPT", "PER 100"), rows))
    if not rows:
        lines.append(f"nobody was issued stock between {since.isoformat()} and {until.isoformat()}")
    else:
        worst = found[0]
        lines.append("")
        lines.append(
            f"{len(found)} customer(s), {worst.party_code} the weakest at {worst.rate:.1f} back "
            f"per hundred issued"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "weakest_rate": found[0].rate if found else 0.0,
        "parties": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "issued", "returned", "kept", "rate"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
