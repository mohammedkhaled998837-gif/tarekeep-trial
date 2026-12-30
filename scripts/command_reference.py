"""Write the command reference from the command line itself.

A reference written by hand drifts the day someone adds a command, and the drift
is invisible until a user types the command the reference promised. This reads
the parser and writes the list, and ``--check`` fails when the file on disk is
not the list the parser produces now.

    python scripts/command_reference.py           # rewrite docs-commands.md
    python scripts/command_reference.py --check   # fail if it is stale
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

import click

from tarekeep.cli.main import main

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = PROJECT_ROOT / "docs-commands.md"

HEADER = """# Command reference

Every command the parser accepts, with the line of help it prints. The file is
written from the parser by `python scripts/command_reference.py`; a command that
is missing here is a command nobody wrote down, and a command listed here that
the parser does not know is a promise the tool cannot keep.
`tests/test_command_reference.py` fails if this file and the parser disagree.

"""


def walk(
    group: click.Group, prefix: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], click.Command]]:
    """Every command under this group, group commands included, in name order."""
    for name in sorted(group.commands):
        command = group.commands[name]
        path = (*prefix, name)
        yield path, command
        if isinstance(command, click.Group):
            yield from walk(command, path)


def rows() -> list[tuple[str, str]]:
    """The command paths with their one-line help, the way the file lists them."""
    listed: list[tuple[str, str]] = [("tarekeep", main.get_short_help_str(limit=200))]
    for path, command in walk(main):
        listed.append(("tarekeep " + " ".join(path), command.get_short_help_str(limit=200)))
    return listed


def render() -> str:
    """The reference as text: one section per top-level group."""
    lines = [HEADER.rstrip("\n"), ""]
    section = None
    for path, summary in rows():
        top = path.split(" ")[1] if path.count(" ") >= 1 else ""
        heading = f"## {top}" if top else "## tarekeep"
        if heading != section:
            if section is not None:
                lines.append("")
            lines.extend([heading, ""])
            section = heading
        lines.append(f"- `{path}` - {summary}")
    return "\n".join(lines).rstrip("\n") + "\n"


def main_cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check the command reference.")
    parser.add_argument("--check", action="store_true", help="fail if the file is stale")
    arguments = parser.parse_args(argv)
    wanted = render()
    current = REFERENCE.read_text(encoding="utf-8") if REFERENCE.exists() else ""
    if arguments.check:
        if current != wanted:
            print(
                "docs-commands.md is not what the parser produces; "
                "run python scripts/command_reference.py",
                file=sys.stderr,
            )
            return 1
        print(f"docs-commands.md matches the parser: {len(rows())} commands")
        return 0
    REFERENCE.write_text(wanted, encoding="utf-8")
    print(f"wrote {REFERENCE.name}: {len(rows())} commands")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_cli())
