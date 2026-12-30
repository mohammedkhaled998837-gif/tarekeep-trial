"""The version the package reports, and the one its own changelog claims.

A release that tags the tree without moving the number leaves ``--version`` and
the health check reporting a build nobody can find, which is the first thing a
reader of the repository checks. The changelog heading is the anchor: it is the
one place a release is written down in the same commit that ships it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tarekeep import __version__
from tarekeep.cli.main import entrypoint

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
HEADING = re.compile(r"^## \[?(?P<version>\d+\.\d+\.\d+)\]?", re.MULTILINE)


def latest_release() -> str:
    """The newest version the changelog records."""
    found = HEADING.search(CHANGELOG.read_text(encoding="utf-8"))
    assert found is not None, "the changelog has no release heading"
    return found.group("version")


def test_the_package_reports_the_version_the_changelog_claims() -> None:
    assert __version__ == latest_release()


def test_the_version_command_prints_the_same_number(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert entrypoint(["--version"]) == 0
    printed = capsys.readouterr().out.strip().splitlines()[0]
    assert printed == f"tarekeep, version {latest_release()}"
