"""The depot read one label at a time."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.tag_summary import tag_summaries, tag_summary
from tarekeep.money import format_cents


@reports.command("tag-summary")
@click.option("--tag", "tag", default=None, help="Only one label.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def tag_summary_report(context: AppContext, tag: str | None, out_path: str | None) -> None:
    """Every label with what its customers hold and what cash is on the books."""
    connection = context.database.connection
    today = context.clock.now().date()
    found = (
        [tag_summary(connection, tag=tag, on=today)]
        if tag is not None
        else tag_summaries(connection, on=today)
    )
    rows = [
        (
            item.tag,
            str(item.parties),
            str(item.containers_out),
            format_cents(item.value_cents),
            format_cents(item.cash_cents),
            format_cents(item.gap_cents),
        )
        for item in found
    ]
    lines = list(table(("TAG", "PARTIES", "OUT", "VALUE", "CASH", "GAP"), rows))
    lines.append("")
    lines.append(
        f"{len(found)} label(s) over {sum(item.parties for item in found)} customer(s)"
        if found
        else "no customer carries a label yet"
    )
    payload: dict[str, object] = {
        "tags": [item.payload() for item in found],
        "count": len(found),
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("tag", "parties", "containers_out", "value", "cash", "gap"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
