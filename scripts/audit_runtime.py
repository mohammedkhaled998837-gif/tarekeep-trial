"""Audit what actually ships, not the toolchain that builds it.

``pip-audit`` over the whole lock file reports on pytest, ruff, mypy and their
transitive dependencies - code that never reaches a user's machine. A red audit
for a development-only package is not a finding about this project, and leaving
the build red on one teaches everyone to ignore the build.

So the audit measures the runtime set: the packages ``pip install tarekeep``
brings, resolved from the lock file with the development group left out. A red
result here is a real finding about shipped code, and it is fixed by upgrading,
never by allowing the step to fail.

    python scripts/audit_runtime.py            # export, then audit the runtime set
    python scripts/audit_runtime.py --write    # write the pins to a file and stop

The dev-only exception list lives in SECURITY.md; nothing is exempted here.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXPORT = ("uv", "export", "--frozen", "--format", "requirements-txt", "--no-emit-project")


class Refused(Exception):
    """The audit could not be trusted to mean anything."""


def run(command: Sequence[str], root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argument lists, no shell
        list(command),
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def pins(requirements: str) -> dict[str, str]:
    """The ``name==version`` pairs in an exported requirements file.

    A continuation line is joined to its logical line first: ``uv export`` wraps
    hashes across lines, and a parser that reads physical lines sees only the first
    hash and drops the rest of the requirement.
    """
    found: dict[str, str] = {}
    logical: list[str] = []
    buffer = ""
    for line in requirements.splitlines():
        if line.lstrip().startswith("#"):
            continue
        stripped = line.rstrip()
        if stripped.endswith("\\"):
            buffer += stripped[:-1].strip() + " "
            continue
        buffer += stripped
        if buffer.strip():
            logical.append(buffer.strip())
        buffer = ""
    if buffer.strip():
        logical.append(buffer.strip())
    for requirement in logical:
        head = requirement.split(";")[0].split("--hash")[0].strip()
        if "==" not in head:
            continue
        name, _, version = head.partition("==")
        found[name.strip().lower()] = version.strip()
    return found


def runtime_pins(full: str, runtime: str) -> tuple[dict[str, str], dict[str, str]]:
    """The shipped pins, and the ones only the toolchain has.

    The second set is the answer to "why is the build red": those are the packages
    the audit is not asked about, and it is checked to be non-empty so a change that
    quietly pulled a development tool into the runtime set cannot pass as clean.
    """
    shipped = pins(runtime)
    everything = pins(full)
    if not shipped:
        raise Refused("the runtime export is empty; the audit would check nothing")
    development_only = {
        name: version for name, version in everything.items() if name not in shipped
    }
    if not development_only:
        raise Refused(
            "the runtime and full exports are the same set, so the development group "
            "was not excluded and the audit is measuring the wrong thing"
        )
    overlap = sorted(set(shipped) & set(development_only))
    if overlap:
        raise Refused(f"these are both shipped and dev-only, which cannot be: {overlap}")
    return shipped, development_only


def export(root: Path, *, development: bool) -> str:
    command = list(EXPORT) + ([] if development else ["--no-dev"])
    result = run(command, root)
    if result.returncode != 0:
        raise Refused(f"uv export failed:\n{result.stdout}{result.stderr}")
    return result.stdout


def audit_file(shipped: dict[str, str], directory: Path) -> Path:
    path = directory / "runtime-requirements.txt"
    lines = [f"{name}=={version}" for name, version in sorted(shipped.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main(argv: Sequence[str] | None = None, root: Path = PROJECT_ROOT) -> int:
    parser = argparse.ArgumentParser(description="Audit the packages tarekeep actually ships.")
    parser.add_argument("--write", action="store_true", help="write the runtime pins and stop")
    arguments = parser.parse_args(argv)
    try:
        shipped, development_only = runtime_pins(
            export(root, development=True), export(root, development=False)
        )
    except Refused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 1
    print(f"runtime packages: {len(shipped)} ({', '.join(sorted(shipped))})")
    print(f"development-only packages, not audited: {len(development_only)}")
    with tempfile.TemporaryDirectory() as directory:
        path = audit_file(shipped, Path(directory))
        print(f"pins written to {path}")
        if arguments.write:
            print(path.read_text(encoding="utf-8"), end="")
            return 0
        result = run([sys.executable, "-m", "pip_audit", "-r", str(path), "--strict"], root)
    if result.returncode != 0:
        print(result.stdout + result.stderr, file=sys.stderr)
        print("refused: the runtime set has a known vulnerability; upgrade it", file=sys.stderr)
        return 1
    print(result.stdout.strip() or "no known vulnerabilities in the runtime set")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
