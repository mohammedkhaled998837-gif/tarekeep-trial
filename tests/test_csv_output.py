"""An export is data a spreadsheet opens, and a name can be a formula.

A party called `=HYPERLINK("http://…")` is a name somebody typed; the CSV writer is
what turns it into something Excel runs. These tests hold the guard on both sides: the
formula-shaped cells are neutralised, and the numbers in the same column are not.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from tarekeep.cli.csv_output import neutralise, write_csv


@pytest.mark.parametrize(
    "cell",
    ["=1+1", "+1", "-1+1", "@SUM(A1)", "\tcmd", "\rcmd", '=HYPERLINK("http://x.example")'],
)
def test_a_cell_a_spreadsheet_would_run_is_prefixed(cell: str) -> None:
    assert neutralise(cell).startswith("'")


@pytest.mark.parametrize("cell", ["Acme Bakeries", "", "12.50", "-5.00", "0", "1e5"])
def test_an_ordinary_cell_is_left_alone(cell: str) -> None:
    assert neutralise(cell) == cell


def test_a_negative_number_stays_a_number() -> None:
    """A difference column is full of them, and a quoted minus breaks the column."""
    assert neutralise("-5.00") == "-5.00"
    assert neutralise("-5") == "-5"


def test_the_file_it_writes_carries_the_guard(tmp_path: Path) -> None:
    target = write_csv(
        str(tmp_path / "parties.csv"),
        headers=("code", "name"),
        rows=[("=ACME", "=cmd|' /C calc'!A0"), ("BORE", "Borealis Foods")],
    )

    written = list(csv.reader(target.read_text(encoding="utf-8").splitlines()))
    assert written[0] == ["code", "name"]
    assert written[1][0].startswith("'") and written[1][1].startswith("'")
    assert written[2] == ["BORE", "Borealis Foods"]
