"""The page that goes with a run of aged-loss write-offs.

Stock that has been out past the aged-loss threshold is written off in one run, and the only record
of what the run did is a row in a table nobody reads. This writes the page: the day of the run, the
threshold it applied, what it took out of the pool and what it charged, so the write-off is a
document the depot can hand to an auditor or a customer.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date
from tarekeep.domain.letter_render import (
    detail_list,
    heading_line,
    page,
    paragraph,
    rows_table,
)
from tarekeep.money import format_cents


@dataclass(frozen=True)
class WriteoffRun:
    """One aged-loss run and what it took out of the pool."""

    run_id: str
    as_of: date
    threshold_days: int
    holdings: int
    quantity: int
    value_cents: int
    dry_run: bool

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "run": self.run_id,
            "as_of": self.as_of.isoformat(),
            "threshold_days": self.threshold_days,
            "holdings": self.holdings,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "dry_run": self.dry_run,
        }


def writeoff_run_note(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[str, tuple[WriteoffRun, ...]]:
    """The note for the runs in a period, and the runs it names."""
    rows = connection.execute(
        """
        SELECT id, as_of, threshold_days, holdings_touched, quantity, value_cents, dry_run
        FROM aged_loss_runs
        WHERE dry_run=0 AND as_of >= :since AND as_of <= :until
        ORDER BY as_of, id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    runs = tuple(
        WriteoffRun(
            run_id=str(row[0]),
            as_of=datetime.fromisoformat(str(row[1])).date(),
            threshold_days=int(row[2]),
            holdings=int(row[3]),
            quantity=int(row[4]),
            value_cents=int(row[5]),
            dry_run=bool(row[6]),
        )
        for row in rows
    )
    total = sum(item.value_cents for item in runs)
    body: list[str] = [
        heading_line("Stock written off as aged"),
        *detail_list(
            [
                ("From", since.isoformat()),
                ("To", until.isoformat()),
                ("Runs", str(len(runs))),
                ("Containers", str(sum(item.quantity for item in runs))),
                ("Deposit charged", format_cents(total)),
            ]
        ),
        paragraph(
            "Aged stock is written off once it has been out longer than the depot's threshold. "
            "Each line below is one run: the day it looked at the book and what it took out."
        ),
    ]
    if runs:
        body.extend(
            rows_table(
                ("RUN", "AS OF", "AFTER DAYS", "CONTAINERS", "DEPOSIT", "KIND"),
                [
                    (
                        item.run_id,
                        item.as_of.isoformat(),
                        str(item.threshold_days),
                        str(item.quantity),
                        format_cents(item.value_cents),
                        "dry run" if item.dry_run else "written off",
                    )
                    for item in runs
                ],
            )
        )
    else:
        body.append(paragraph("Nothing was written off as aged in this period."))
    return page(title="Aged write-offs", heading="Stock written off as aged", lines=body), runs
