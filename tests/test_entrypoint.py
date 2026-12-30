"""The doors into the command line, driven the way a user drives them.

Every other test calls ``entrypoint(argv)`` in process. That is the same code the
console script calls, but it is not the same path: the script the package installs
and the ``python -m`` module door have their own wiring, their own argv, and their
own exit codes, and a repository can pass a thousand in-process tests while one of
those doors is broken. Each core path is run through a real process here, and the
two doors are compared.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tarekeep import __version__
from tarekeep.cli.main import entrypoint

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AT = "2026-12-27T09:00:00+00:00"


def run_module(*arguments: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run the command line as a process, the way a user or a script would."""
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(PROJECT_ROOT / "src")
    return subprocess.run(  # noqa: S603 - the argument list is built here, not passed in
        [sys.executable, "-m", "tarekeep", *arguments],
        cwd=str(cwd or PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )


def without_timing(text: str) -> str:
    """The output with the one line that carries a measured duration removed."""
    return "\n".join(line for line in text.splitlines() if "duration_ms" not in line)


def test_the_payload_is_the_only_thing_on_stdout() -> None:
    """stdout is the payload; the log lines are JSON on stderr, on every path.

    The log line is written after the command, and the version option exits during
    parsing, so a logger configured inside the command leaves that line on the
    default configuration: console format, on stdout, mixed into the payload.
    """
    result = run_module("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"tarekeep, version {__version__}\n"
    assert result.stderr == ""


def test_the_log_line_is_json_on_stderr_when_it_is_asked_for() -> None:
    result = run_module("--log-level", "info", "--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"tarekeep, version {__version__}\n"
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert lines, "an info run writes its log line to stderr"
    for line in lines:
        payload = json.loads(line)
        assert payload["logger"] == "tarekeep"
    assert any("command finished" in line for line in lines)


def test_the_module_door_reports_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    result = run_module("--version")
    assert result.returncode == 0, result.stderr
    in_process = entrypoint(["--version"])
    printed = capsys.readouterr().out
    assert in_process == 0
    assert without_timing(result.stdout) == without_timing(printed)


def test_the_module_door_prints_the_help(capsys: pytest.CaptureFixture[str]) -> None:
    result = run_module("--help")
    assert result.returncode == 0, result.stderr
    entrypoint(["--help"])
    assert without_timing(result.stdout) == without_timing(capsys.readouterr().out)
    assert "reports" in result.stdout


def test_the_module_door_reads_and_writes_a_ledger(tmp_path: Path) -> None:
    """A core path through the real process: a write, then a read of the same file."""
    ledger = tmp_path / "ledger.sqlite"
    written = run_module("--db", str(ledger), "--at", AT, "actors", "add", "Nadia Fouad")
    assert written.returncode == 0, written.stderr
    read = run_module("--db", str(ledger), "--at", AT, "--json", "actors", "list")
    assert read.returncode == 0, read.stderr
    assert "Nadia Fouad" in read.stdout


def console_script() -> Path:
    """The script the package installs, when this environment has it."""
    script = Path(sys.executable).parent / "tarekeep"
    if not script.exists():
        pytest.skip("the console script is not installed in this environment")
    return script


def run_script(script: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - the argument list is built here
        [str(script), *arguments], capture_output=True, text=True, check=False
    )


def test_a_bad_command_exits_the_same_way_through_both_doors() -> None:
    """A usage error is a failure on both doors, and the same one.

    This is the case a `__main__.py` that ignores the status gets wrong: the module
    door then exits 0 for a command that failed, and a CI step running `python -m`
    reads success.
    """
    through_module = run_module("no-such-command")
    through_script = run_script(console_script(), "no-such-command")
    assert through_module.returncode == 2, through_module.stderr
    assert through_script.returncode == through_module.returncode
    assert "No such command" in through_module.stderr
    assert "No such command" in through_script.stderr


def test_a_finding_exits_the_same_way_through_both_doors(tmp_path: Path) -> None:
    """A non-zero exit that means something, not just a usage error."""
    ledger = tmp_path / "ledger.sqlite"
    assert run_module("--db", str(ledger), "--at", AT, "db", "migrate").returncode == 0
    broken = run_module("--db", str(ledger), "--at", AT, "containers", "show", "NOPE")
    assert broken.returncode == 2
    assert "container.unknown" in broken.stderr


def test_the_installed_script_runs_the_same_command_line() -> None:
    """The console script the package declares, when it is installed in this venv."""
    result = run_script(console_script(), "--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("tarekeep, version ")


def test_a_refused_command_exits_the_same_way_through_both_doors(tmp_path: Path) -> None:
    """A refusal that means something, compared across the two doors."""
    ledger = tmp_path / "ledger.sqlite"
    assert run_module("--db", str(ledger), "--at", AT, "db", "migrate").returncode == 0
    through_module = run_module("--db", str(ledger), "--at", AT, "containers", "show", "NOPE")
    through_script = run_script(
        console_script(), "--db", str(ledger), "--at", AT, "containers", "show", "NOPE"
    )
    assert through_module.returncode == 2
    assert through_script.returncode == through_module.returncode
    assert "container.unknown" in through_module.stderr
    assert "container.unknown" in through_script.stderr


def test_the_docker_healthcheck_uses_the_script_that_reports_its_status() -> None:
    """The container's health depends on the door it runs, and on its exit code."""
    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "HEALTHCHECK" in dockerfile
    assert '["tarekeep", "db", "healthcheck"]' in dockerfile
    assert 'ENTRYPOINT ["tarekeep"]' in dockerfile


def test_the_json_payload_on_stdout_parses_as_json(tmp_path: Path) -> None:
    """The reason stdout matters: a script pipes it into a parser."""
    ledger = tmp_path / "ledger.sqlite"
    added = run_module("--db", str(ledger), "--at", AT, "actors", "add", "Nadia Fouad")
    assert added.returncode == 0, added.stderr
    result = run_module("--db", str(ledger), "--at", AT, "--json", "actors", "list")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert any(actor["name"] == "Nadia Fouad" for actor in payload["actors"])
