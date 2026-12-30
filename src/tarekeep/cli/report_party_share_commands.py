"""How much of the book each customer is."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.party_share import party_shares
from tarekeep.money import format_cents

TOP_SHARE = 4


@reports.command("party-share")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def party_share_report(context: AppContext, out_path: str | None) -> None:
    """Each customer's share of the deposit book, the biggest first."""
    shares, total = party_shares(context.database.connection)
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.quantity),
            format_cents(item.value_cents),
            f"{item.share(total):.1f}%",
        )
        for item in shares
    ]
    lines = list(table(("PARTY", "NAME", "OUT", "VALUE", "SHARE"), rows))
    if not rows:
        lines.append("no customer is holding stock")
    else:
        biggest = shares[:TOP_SHARE]
        lines.append("")
        lines.append(
            f"{len(shares)} customer(s) carry {format_cents(total)}; the top {len(biggest)} "
            f"carry {sum(item.share(total) for item in biggest):.1f}%"
        )
    payload: dict[str, object] = {
        "total_cents": total,
        "top_share": round(sum(item.share(total) for item in shares[:TOP_SHARE]), 1),
        "parties": [item.payload(total) for item in shares],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "quantity", "value", "share"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
