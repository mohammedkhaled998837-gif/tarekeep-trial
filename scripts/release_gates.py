"""The gates a release has to pass, and the log of what they answered.

The release script owns the decision to tag; this owns the checks that decision rests
on. They are apart because the test gate alone runs for a minute and its answer has to
be written down and read back between calls, which is a different job from tagging.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:  # a script, not a package: it imports its sibling by name
    sys.path.insert(0, _SCRIPT_DIR)

from release_log import (  # noqa: E402
    GateResult,
    Refused,
    read_gate_log,
    write_gate_log,
)


@dataclass(frozen=True)
class Gate:
    """One blocking check a release has to pass."""

    name: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class CiOnlyGate:
    """A gate that needs a machine the releasing laptop is not: network or docker.

    It blocks in the workflow and nowhere else, and it is never made
    ``continue-on-error`` to get past a red result: a red one is a finding to fix.
    """

    name: str
    marker: str
    where: tuple[str, ...]
    why: str


# The local gates. Every one of them runs on a plain checkout with no network, so
# the releasing machine can run them too, and the workflow must run the same list
# with the same numbers. tests/test_gate_consistency.py holds the two together.
GATES = (
    # No -q: the project's own addopts already quieten the run, and a doubled quiet
    # removes the summary line the test count is read from. The coverage floor is the
    # workflow's number, carried here so a release cannot be tagged under it.
    Gate(
        "tests",
        (
            "python",
            "-m",
            "pytest",
            "--cov=tarekeep",
            "--cov-report=term-missing",
            "--cov-fail-under=96",
        ),
    ),
    Gate("lint", ("ruff", "check", ".")),
    Gate("format", ("ruff", "format", "--check", ".")),
    Gate("command-reference", ("python", "scripts/command_reference.py", "--check")),
    Gate("security", ("ruff", "check", "--select", "S", "src")),
    Gate("types", ("mypy",)),
)

# The gates that belong to the workflow alone, because the releasing machine has no
# network and no docker. Their absence from GATES is the point, not an oversight.
CI_ONLY_GATES = (
    CiOnlyGate(
        "dependency audit",
        "scripts/audit_runtime.py",
        ("ci.yml",),
        "resolves the shipped set against the package index, which needs the network",
    ),
    CiOnlyGate(
        "wheel build and install",
        "uv build",
        ("ci.yml",),
        "builds the artefact and installs it into a fresh virtualenv",
    ),
    CiOnlyGate(
        "fresh install and full suite",
        "install -e",
        ("ci.yml",),
        "installs the package and its extras into a new virtualenv, which needs the index",
    ),
    CiOnlyGate(
        "cross-platform matrix",
        "fail-fast: false",
        ("ci.yml",),
        "runs the suite on three operating systems and three interpreters",
    ),
    CiOnlyGate(
        "publish the release",
        "gh release create",
        ("release.yml",),
        "writes the GitHub release, which needs a token and the network",
    ),
)

# A red gate stays red and blocking. The only step allowed to be
# continue-on-error is one recorded here with the reason it is a report and not a
# gate, and the reason is written into the changelog of the release that carries it.
RECORDED_EXCEPTIONS = {
    "Duplication report": (
        "informational: the similarity numbers rise when the command layer is "
        "consistent, so the report prints them and the changelog records them; "
        "the zero-threshold check inside it still runs"
    ),
}

# Steps in release.yml that are not gates: the toolchain install and the check that
# the tag names the version the package declares (release.py's version check covers
# the same ground before the tag exists).
RELEASE_SETUP_STEPS = ("Install the locked toolchain", "Check the tag matches the package version")


Runner = Callable[..., "subprocess.CompletedProcess[str]"]

# The test gate is the slow one, and a caller may have a shorter budget than the suite
# needs. It runs in shards over the same files, each shard appending to one coverage
# data file, and one coverage report at the end holds the same 96% floor. Nothing is
# skipped and nothing is relaxed: the same files, the same number.
TESTS_SHARDS = 3


def run(
    command: Sequence[str],
    root: Path,
    input_text: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one command in the repository, keeping its output for the report."""
    environment = None if env is None else {**os.environ, **env}
    return subprocess.run(  # noqa: S603 - the argument list is fixed by the caller
        list(command),
        cwd=root,
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )


def require_gates(failures: Sequence[tuple[Gate, str]]) -> None:
    """Every gate is blocking; the first red one stops the release."""
    for gate, output in failures:
        tail = "\n".join(output.strip().splitlines()[-15:])
        raise Refused(f"gate '{gate.name}' is red:\n{tail}")


PASSED = re.compile(r"(?P<count>\d+) passed")


def count_passed(output: str) -> int | None:
    """How many cases the test gate ran, read from its own summary line."""
    found = PASSED.search(output)
    return None if found is None else int(found.group("count"))


def test_shards(root: Path, shards: int = TESTS_SHARDS) -> list[list[str]]:
    """The test files split into balanced batches, each its own pytest call."""
    files = sorted(
        str(path.relative_to(root))
        for path in (root / "tests").glob("*.py")
        if path.name != "conftest.py"
    )
    if not files:
        raise Refused("no test files to run")
    size = max(1, (len(files) + shards - 1) // shards)
    return [files[index : index + size] for index in range(0, len(files), size)]


def run_the_tests_gate(
    gate: Gate,
    root: Path,
    run_command: Runner,
    log: list[str],
    coverage_file: Path,
) -> tuple[int, str, int | None]:
    """The test gate in shards, then one coverage report against the same floor.

    The count is the sum of what the shards reported, and ``None`` when none of them
    printed a summary - the tag leaves the number out rather than claiming zero.
    """
    passed = 0
    counted = False
    output = ""
    for number, batch in enumerate(test_shards(root), start=1):
        command = (
            "python",
            "-m",
            "pytest",
            "--cov=tarekeep",
            "--cov-append",
            *batch,
        )
        result = run_command(list(command), root, None, {"COVERAGE_FILE": str(coverage_file)})
        log.append(
            f"gate {gate.name}: shard {number} {'green' if result.returncode == 0 else 'red'}"
        )
        output += result.stdout + result.stderr
        shard_passed = count_passed(result.stdout + result.stderr)
        if shard_passed is not None:
            counted = True
            passed += shard_passed
        if result.returncode != 0:
            return result.returncode, output, passed if counted else None
    floor = (
        "python",
        "-m",
        "coverage",
        "report",
        "--fail-under=96",
        "--show-missing",
    )
    report = run_command(list(floor), root, None, {"COVERAGE_FILE": str(coverage_file)})
    log.append(f"gate {gate.name}: coverage {'green' if report.returncode == 0 else 'red'}")
    output += report.stdout + report.stderr
    log.append(f"tests: {passed if counted else 'unknown'}")
    return report.returncode, output, passed if counted else None


def run_the_gates(
    gates: Sequence[Gate],
    root: Path,
    run_command: Runner,
    log: list[str],
) -> tuple[list[GateResult], int | None]:
    """Run every gate, keep its answer, and refuse the release on the first red one."""
    failures: list[tuple[Gate, str]] = []
    results: list[GateResult] = []
    tests: int | None = None
    coverage_file = Path(tempfile.gettempdir()) / f"{root.name}-release.coverage"
    coverage_file.unlink(missing_ok=True)
    for gate in gates:
        if gate.name == "tests":
            code, output, passed = run_the_tests_gate(gate, root, run_command, log, coverage_file)
            tests = passed
            results.append(GateResult(gate.name, gate.command, code))
            if code != 0:
                failures.append((gate, output))
            continue
        result = run_command(list(gate.command), root)
        results.append(GateResult(gate.name, gate.command, result.returncode))
        log.append(f"gate {gate.name}: {'green' if result.returncode == 0 else 'red'}")
        if gate.name == "tests":
            tests = count_passed(result.stdout + result.stderr)
            log.append(f"tests: {tests if tests is not None else 'unknown'}")
        if result.returncode != 0:
            failures.append((gate, result.stdout + result.stderr))
    require_gates(failures)
    return results, tests


def head_of(root: Path, run_command: Runner = run) -> str:
    """The commit the gates are about to run on."""
    found = run_command(["git", "rev-parse", "HEAD"], root)
    if found.returncode != 0:
        raise Refused(f"git rev-parse failed:\n{found.stderr}")
    return found.stdout.strip()


def record_gates(
    names: Sequence[str],
    *,
    root: Path = PROJECT_ROOT,
    run_command: Runner = run,
    now: datetime | None = None,
) -> list[str]:
    """Run the named gates and add their answers to the log for this commit.

    The test gate alone is a minute, which is longer than some callers allow, so the
    gates can be run in batches: each batch is recorded, and the tag reads the whole
    set back. A batch for another commit starts a new log rather than mixing two.
    """
    moment = datetime.now(timezone.utc) if now is None else now
    known = {gate.name: gate for gate in GATES}
    unknown = [name for name in names if name not in known]
    if unknown:
        raise Refused(f"no such gate: {', '.join(unknown)}")
    chosen = [known[name] for name in names]
    head = head_of(root, run_command)
    lines: list[str] = []
    results, _ = run_the_gates(chosen, root, run_command, lines)
    kept: list[GateResult] = []
    existing = read_gate_log(root)
    if existing is not None and str(existing.get("head", "")) == head:
        fresh = {result.name for result in results}
        kept = [
            GateResult(str(entry["name"]), tuple(entry["command"]), int(entry["code"]))
            for entry in existing["gates"]  # type: ignore[union-attr]
            if str(entry["name"]) not in fresh
        ]
    write_gate_log(root, head=head, results=kept + results, now=moment)
    recorded = {result.name for result in kept + results}
    missing = [gate.name for gate in GATES if gate.name not in recorded]
    lines.append(f"recorded: {', '.join(sorted(recorded))}")
    lines.append(f"still to run: {', '.join(missing) if missing else 'nothing'}")
    return lines
