"""The gates are announced once, and this holds the announcement to the workflows.

A gate that fails in the build but not in ``scripts/release.py`` lets a red tree
be tagged; a gate that fails before the tag but not in the build lets a tagged
tree go red afterwards. Both are the same mistake: the same check declared in one
place only. So the two lists live in ``scripts/release.py`` - ``GATES`` for the
ones the releasing machine can run, ``CI_ONLY_GATES`` for the ones it cannot -
and these tests read the workflows and compare.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
STEP_START = re.compile(r"^      - ")
NAME = re.compile(r"^[ \t]*-?[ \t]*name:[ \t]*(?P<name>.+)$", re.MULTILINE)


def release_script() -> ModuleType:
    """``scripts/release.py`` loaded by path: it is a script, not an importable module."""
    spec = importlib.util.spec_from_file_location(
        "release_script_under_test", ROOT / "scripts" / "release.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # The dataclasses in the script resolve their own module while it is being
    # executed, so it has to be registered before the body runs.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def steps(path: Path) -> list[tuple[str, str]]:
    """Every step of a workflow as (name, body), read from its indentation."""
    found: list[list[str]] = []
    current: list[str] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if STEP_START.match(line):
            if current is not None:
                found.append(current)
            current = [line]
        elif current is not None:
            if line.strip() and not line.startswith("      "):
                found.append(current)
                current = None
            else:
                current.append(line)
    if current is not None:
        found.append(current)
    bodies = ["\n".join(block) for block in found]
    return [(step_name(body), body) for body in bodies]


def step_name(body: str) -> str:
    found = NAME.search(body)
    return "" if found is None else found.group("name").strip().strip('"')


def signature(text: str) -> str:
    """A command with the wrappers removed, so the same gate reads the same twice.

    ``uv run`` and ``python -m`` are how the command is reached, not what it
    checks; ``-q`` is how much it prints. What is left is the tool and the numbers.
    """
    tokens = [token for token in text.split() if token not in {"uv", "run", "-q", "--quiet"}]
    joined = " ".join(tokens)
    return joined.replace("python -m pytest", "pytest").replace("python scripts/", "scripts/")


def workflow(name: str) -> list[tuple[str, str]]:
    return steps(WORKFLOWS / name)


def test_every_local_gate_runs_in_the_build_and_before_the_tag() -> None:
    gates = release_script().GATES
    assert [gate.name for gate in gates] == [
        "tests",
        "lint",
        "format",
        "command-reference",
        "security",
        "types",
    ]
    for gate in gates:
        wanted = signature(" ".join(gate.command))
        for name in ("ci.yml", "release.yml"):
            bodies = [signature(body) for _, body in workflow(name)]
            assert any(wanted in body for body in bodies), (
                f"gate '{gate.name}' ({wanted}) does not run in {name}"
            )


def test_the_coverage_floor_is_the_same_number_in_both_places() -> None:
    tests_gate = next(gate for gate in release_script().GATES if gate.name == "tests")
    joined = " ".join(tests_gate.command)
    assert "--cov-fail-under=96" in joined
    for name in ("ci.yml", "release.yml"):
        assert "--cov-fail-under=96" in (WORKFLOWS / name).read_text(encoding="utf-8"), name


def test_every_ci_only_gate_is_in_the_build_and_not_in_the_local_list() -> None:
    script = release_script()
    local = " ".join(" ".join(gate.command) for gate in script.GATES)
    for gate in script.CI_ONLY_GATES:
        assert gate.marker not in local, f"'{gate.name}' needs a machine the release does not have"
        for name in gate.where:
            assert gate.marker in (WORKFLOWS / name).read_text(encoding="utf-8"), (
                f"CI-only gate '{gate.name}' is missing from {name}"
            )
        assert gate.why.strip(), f"'{gate.name}' says nothing about why it is CI-only"


def test_a_ci_only_gate_is_never_made_informational() -> None:
    script = release_script()
    for name in ("ci.yml", "release.yml"):
        for step, body in workflow(name):
            if "continue-on-error: true" not in body:
                continue
            for gate in script.CI_ONLY_GATES:
                assert gate.marker not in body, (
                    f"'{step}' carries a CI-only gate and is allowed to fail; "
                    "a red CI-only gate is a finding, not a warning"
                )


def test_only_a_recorded_exception_may_continue_on_error() -> None:
    recorded = release_script().RECORDED_EXCEPTIONS
    seen = set()
    for name in ("ci.yml", "release.yml"):
        for step, body in workflow(name):
            if "continue-on-error: true" not in body:
                continue
            assert step in recorded, f"'{step}' may fail without saying why"
            seen.add(step)
    assert seen == set(recorded), (
        f"recorded exceptions that no workflow uses: {set(recorded) - seen}"
    )


def test_the_release_workflow_has_no_unclassified_step() -> None:
    """A step in release.yml that is red and not in release.py is the contradiction.

    Every step there is one of three things: a local gate (in ``GATES``), a CI-only
    gate (in ``CI_ONLY_GATES``), or setup named in ``RELEASE_SETUP_STEPS``. A new
    step has to be added to one of those lists, which is where the decision gets
    made and written down.
    """
    script = release_script()
    local = [signature(" ".join(gate.command)) for gate in script.GATES]
    markers = [gate.marker for gate in script.CI_ONLY_GATES]
    for step, body in workflow("release.yml"):
        body_signature = signature(body)
        classified = (
            "run:" not in body  # a step that only uses an action runs no command
            or any(wanted in body_signature for wanted in local)
            or any(marker in body for marker in markers)
            or step in script.RELEASE_SETUP_STEPS
        )
        assert classified, f"step '{step}' is in release.yml and declared nowhere"
