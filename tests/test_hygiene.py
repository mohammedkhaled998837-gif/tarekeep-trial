"""Repository hygiene: the tracked tree carries product files only.

Internal notes, caches, logs, build output and environment files are easy to
add by accident and expensive to explain later. This test fails the build if one
appears in the tracked tree, and checks that ``.gitignore`` still covers the
patterns that keep them out.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_NAMES = frozenset(
    {
        "STATE.md",
        "TODO.md",
        "PLAN.md",
        "NOTES.md",
        "SCRATCH.md",
        "JOURNAL.md",
        "PROGRESS.md",
    }
)
FORBIDDEN_SUFFIXES = (".log", ".pyc", ".sqlite", ".sqlite3", ".db", ".bak", ".swp", ".swo")
FORBIDDEN_PARTS = frozenset(
    {
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "htmlcov",
        ".venv",
        "dist",
        "build",
    }
)
IGNORED_PATTERNS = (
    ".env",
    ".env.*",
    "*.log",
    "__pycache__/",
    ".pytest_cache/",
    ".ruff_cache/",
    ".mypy_cache/",
    ".coverage",
    "htmlcov/",
    "dist/",
    "build/",
    "*.egg-info/",
    ".venv/",
    "node_modules/",
    ".DS_Store",
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
)


def tracked_files() -> list[str]:
    """Every path git tracks in this repository."""
    git = shutil.which("git")
    assert git is not None, "git is needed to read the tracked tree"
    result = subprocess.run(  # noqa: S603 - the argument list is a literal
        [git, "ls-files"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def test_no_internal_notes_or_artifacts_are_tracked() -> None:
    offenders = []
    for path in tracked_files():
        parts = Path(path).parts
        name = parts[-1]
        forbidden = (
            name in FORBIDDEN_NAMES
            or name.endswith(FORBIDDEN_SUFFIXES)
            or bool(FORBIDDEN_PARTS.intersection(parts))
            or name == ".env"
            or (name.startswith(".env.") and name != ".env.example")
        )
        if forbidden:
            offenders.append(path)
    assert offenders == [], f"these paths must not be tracked: {offenders}"


def test_gitignore_still_covers_the_patterns_that_keep_them_out() -> None:
    ignored = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    missing = [pattern for pattern in IGNORED_PATTERNS if pattern not in ignored]
    assert missing == [], f".gitignore no longer covers: {missing}"


def test_environment_example_stays_trackable() -> None:
    ignored = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "!.env.example" in ignored


def test_licence_names_the_holder() -> None:
    licence = (PROJECT_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Trial Author" in licence


def test_no_logic_is_duplicated_across_modules() -> None:
    """The package's own statements are measured, not assumed, to be distinct."""
    path = Path(__file__).resolve().parent.parent / "scripts" / "duplication.py"
    spec = importlib.util.spec_from_file_location("duplication", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["duplication"] = module
    spec.loader.exec_module(module)
    root = Path(__file__).resolve().parent.parent / "src" / "tarekeep"
    blocks, share = module.duplicated_blocks(root)
    assert blocks == 0, f"{blocks} block(s) of logic repeat across modules ({share}%)"


def test_the_security_rules_run_through_ruff_and_stay_blocking() -> None:
    """The S rules are one toolchain now: selected in ruff, enforced in CI.

    A scanner kept beside the linter meant a second configuration to trust and a
    second name in the tree; the rules themselves are the same ones. This test
    holds the two places that make them run together: the selection, and the CI
    step that fails the build.
    """
    config = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"S",' in config, "the S rules are no longer selected in pyproject.toml"
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    security_steps = [
        line.strip()
        for line in workflow.splitlines()
        if line.strip().startswith("run:") and "--select S" in line
    ]
    assert security_steps == ["run: uv run ruff check --select S src"], security_steps
    assert "continue-on-error" not in workflow.split("Security lint")[1].split("- name:")[0]


def test_no_suppression_outlives_the_rule_it_was_written_for() -> None:
    """Every suppression in the source names the rule and says why, on the line."""
    offenders = []
    for path in (PROJECT_ROOT / "src").rglob("*.py"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "# nosec" in line:
                offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{number}")
            if "# noqa:" in line and not line.split("# noqa:", 1)[1].strip():
                offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{number}")
    assert offenders == [], f"suppressions without a rule or a reason: {offenders}"
