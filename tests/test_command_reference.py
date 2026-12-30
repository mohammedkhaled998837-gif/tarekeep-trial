"""The command reference and the parser are the same list, checked both ways.

A command that is written down and not wired to the parser is the cheapest kind
of lie: the gates stay green because every test calls the service, and the user
finds out by typing it. So the reference is generated from the parser, and these
tests fail when the two drift, when a documented command is not reachable from
the root parser, or when a documented line in the README or the runbook names
something the parser does not accept.
"""

from __future__ import annotations

import importlib.util
import re
import shlex
import sys
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = PROJECT_ROOT / "docs-commands.md"
SPEC = importlib.util.spec_from_file_location(
    "command_reference", PROJECT_ROOT / "scripts" / "command_reference.py"
)
assert SPEC is not None and SPEC.loader is not None
reference_script = importlib.util.module_from_spec(SPEC)
sys.modules["command_reference"] = reference_script
SPEC.loader.exec_module(reference_script)

LISTED = re.compile(r"^- `(?P<path>tarekeep[^`]*)` - ", re.MULTILINE)


def listed_paths() -> list[str]:
    """Every command path the reference file lists."""
    text = REFERENCE.read_text(encoding="utf-8")
    return [found.group("path") for found in LISTED.finditer(text)]


def parser_paths() -> list[str]:
    """Every command path the parser actually has."""
    return [path for path, _ in reference_script.rows()]


def resolve(tokens: list[str]) -> tuple[list[str], list[str]]:
    """Walk as far as the parser accepts, and say what was left over.

    Global options come before the command (``--db pool.sqlite reports exposure``),
    so the walk starts at the first token that names a command on the root group.
    """
    node = reference_script.main
    matched: list[str] = []
    start = next((index for index, token in enumerate(tokens) if token in node.commands), None)
    remaining = [] if start is None else list(tokens[start:])
    while remaining and remaining[0] in getattr(node, "commands", {}):
        node = node.commands[remaining.pop(0)]
        matched.append(node.name)
    return matched, remaining


def documented_invocations(name: str) -> list[list[str]]:
    """Every tarekeep line in the fenced blocks of a document."""
    text = (PROJECT_ROOT / name).read_text(encoding="utf-8")
    found: list[list[str]] = []
    inside = False
    joined = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            inside = not inside
            continue
        if not inside:
            continue
        if line.endswith("\\"):
            joined += line[:-1] + " "
            continue
        candidate = (joined + line).strip()
        joined = ""
        if candidate.startswith("tarekeep "):
            found.append(shlex.split(candidate))
    return found


def test_the_reference_lists_every_command_the_parser_has() -> None:
    assert sorted(listed_paths()) == sorted(parser_paths())


def test_the_reference_on_disk_is_what_the_parser_produces_now() -> None:
    assert REFERENCE.read_text(encoding="utf-8") == reference_script.render(), (
        "docs-commands.md is stale; run python scripts/command_reference.py"
    )


def test_every_listed_command_answers_help_from_the_root_parser(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The parser is asked, not the tree: a command nobody registered fails here."""
    unreachable: list[str] = []
    for path in listed_paths():
        capsys.readouterr()
        code = entrypoint([*path.split()[1:], "--help"])
        printed = capsys.readouterr()
        if code != 0 or "No such command" in printed.err:
            unreachable.append(path)
    assert unreachable == [], f"listed but not reachable from the parser: {unreachable}"


@pytest.mark.parametrize("document", ["README.md", "docs-runbook.md"])
def test_documented_invocations_name_commands_the_parser_accepts(document: str) -> None:
    """A line a user will copy must resolve; a group with junk after it does not."""
    broken: list[str] = []
    for invocation in documented_invocations(document):
        matched, remaining = resolve(invocation[1:])
        node = reference_script.main
        for name in matched:
            node = node.commands[name]
        if not matched or (isinstance(node, type(reference_script.main)) and remaining):
            broken.append(" ".join(invocation))
    assert broken == [], f"{document} documents commands the parser rejects: {broken}"


def test_the_readme_points_at_the_command_reference() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs-commands.md" in readme


def test_every_command_is_driven_by_a_test_through_argv() -> None:
    """A command tested only through its service is a command nobody typed.

    The check is the argv itself: each command path has to appear in a test as
    consecutive string arguments, which is what ``entrypoint([...])`` and the
    click runner both take. That is how the service-only test misses a command
    that was never registered.
    """
    sources = "\n".join(
        path.read_text(encoding="utf-8") for path in (PROJECT_ROOT / "tests").glob("*.py")
    )
    quote = "[\"']"
    separator = quote + r",\s*" + quote
    untested: list[str] = []
    for path, command in reference_script.walk(reference_script.main):
        if isinstance(command, type(reference_script.main)):
            continue
        pattern = quote + separator.join(re.escape(part) for part in path) + quote
        if not re.search(pattern, sources):
            untested.append("tarekeep " + " ".join(path))
    assert untested == [], f"commands with no argv test: {untested}"


def test_ci_fails_when_the_reference_was_not_regenerated() -> None:
    """The file is reviewed in the pull request, so CI holds it to the parser."""
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    step = workflow.split("Command reference is current")[1].split("- name:")[0]
    assert "scripts/command_reference.py --check" in step
    assert "continue-on-error" not in step
