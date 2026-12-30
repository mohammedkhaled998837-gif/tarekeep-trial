"""Writing a report as CSV, so a spreadsheet can read what the terminal shows.

The text form is for a person at a counter and the JSON form is for a script;
this is for the accountant who wants the same numbers in a grid.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Sequence
from pathlib import Path

# A cell a spreadsheet would evaluate: these are the characters Excel and LibreOffice
# read as the start of a formula, including the two whitespace ones.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

# A plain number is not a formula, and a difference column is full of them. Without
# this the guard would turn -5.00 into text and break the column it was protecting.
NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def neutralise(cell: str) -> str:
    """A cell a spreadsheet will show, not run.

    A party name is typed by a person, and one that starts with "=" is a formula the
    moment an accountant opens the export: the file is the operator's own data being
    opened in someone else's program, which is exactly where a name becomes code. The
    cell is prefixed with an apostrophe, the spreadsheet convention for "this is text",
    so the name still reads the same in the grid.
    """
    if not cell or NUMBER.fullmatch(cell):
        return cell
    if cell[0] in FORMULA_START:
        return "'" + cell
    return cell


def write_csv(path: str, *, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> Path:
    """Write rows to a CSV file and return where they went."""
    target = Path(path)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([neutralise(header) for header in headers])
        writer.writerows([neutralise(cell) for cell in row] for row in rows)
    return target
