"""The guards around the files people read, and around the tests themselves.

Two things have gone wrong in repositories like this one: a documentation file
lost the section that made it useful and nobody noticed, and a test file was
replaced instead of extended, so the cases it held vanished while every gate
stayed green. Both are silent by nature - the missing thing leaves no trace in a
passing build - so they are checked here, against a table and a floor that are
read from the tree.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GUARDS = PROJECT_ROOT / "docs-guards.md"
FLOORS = PROJECT_ROOT / "tests" / "case-floors.json"
ROW = re.compile(r"^\| (?P<file>[^|]+) \| (?P<test>[^|]+) \| (?P<anchors>[^|]+) \|$")


def guard_rows() -> list[tuple[str, str, list[str]]]:
    """The table: file, the test that guards it, and the anchors it must keep."""
    rows: list[tuple[str, str, list[str]]] = []
    for line in GUARDS.read_text(encoding="utf-8").splitlines():
        found = ROW.match(line.strip())
        if found is None:
            continue
        name = found.group("file").strip()
        if name == "file" or set(name) <= {"-", ":"}:
            continue
        anchors = [part.strip() for part in found.group("anchors").split(";") if part.strip()]
        rows.append((found.group("file").strip(), found.group("test").strip(), anchors))
    return rows


def test_the_guards_table_names_a_file_and_a_test_for_each_row() -> None:
    rows = guard_rows()
    assert len(rows) >= 8
    for name, test_name, anchors in rows:
        assert (PROJECT_ROOT / name).exists(), f"{name} is listed but not in the tree"
        assert anchors, f"{name} is listed with no anchors"
        assert test_name.startswith("test_"), test_name


@pytest.mark.parametrize("row", guard_rows(), ids=lambda row: row[0])
def test_every_guard_file_keeps_its_anchors(row: tuple[str, str, list[str]]) -> None:
    name, _, anchors = row
    text = (PROJECT_ROOT / name).read_text(encoding="utf-8")
    missing = [anchor for anchor in anchors if anchor not in text]
    assert missing == [], f"{name} no longer says: {missing}"


def test_every_guard_test_named_in_the_table_exists() -> None:
    """A row that names a test nobody wrote is a guard in name only."""
    sources = "\n".join(
        path.read_text(encoding="utf-8") for path in (PROJECT_ROOT / "tests").glob("*.py")
    )
    missing = [test_name for _, test_name, _ in guard_rows() if f"def {test_name}(" not in sources]
    assert missing == [], f"named in docs-guards.md but not written: {missing}"


def counted_cases() -> dict[str, int]:
    """Test functions per test file, read from the source, not from a run."""
    counts: dict[str, int] = {}
    for path in sorted((PROJECT_ROOT / "tests").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        counts[path.name] = sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        )
    return counts


def test_no_test_file_loses_cases_or_disappears() -> None:
    """A file may hand its cases to another file, but the suite never loses one.

    Splitting a file that has grown past what one page holds is ordinary tidying, and
    the cases land somewhere. So a file is allowed to drop below its floor only while
    the whole suite is still at or above the sum of the floors: that keeps the rule the
    guard exists for - nothing is quietly deleted - without forbidding the move.
    """
    floors: dict[str, int] = json.loads(FLOORS.read_text(encoding="utf-8"))
    current = counted_cases()
    gone = sorted(name for name in floors if name not in current)
    assert gone == [], f"test files that vanished: {gone}"
    if sum(current.values()) >= sum(floors.values()):
        return
    shrank = sorted(
        f"{name}: {current[name]} < {floor}"
        for name, floor in floors.items()
        if name in current and current[name] < floor
    )
    assert shrank == [], f"test files that lost cases: {shrank}"


def test_the_case_floors_are_raised_when_cases_are_added() -> None:
    """The floor is a record of what exists; a stale floor is how a guard rots."""
    floors: dict[str, int] = json.loads(FLOORS.read_text(encoding="utf-8"))
    current = counted_cases()
    stale = sorted(
        f"{name}: {floor} < {current[name]}"
        for name, floor in floors.items()
        if name in current and floor < current[name]
    )
    assert stale == [], f"raise the floor in tests/case-floors.json: {stale}"


def test_the_total_number_of_cases_never_drops() -> None:
    """The floor for the whole suite, so a case moved between files is still counted."""
    floors: dict[str, int] = json.loads(FLOORS.read_text(encoding="utf-8"))
    assert sum(counted_cases().values()) >= sum(floors.values())
