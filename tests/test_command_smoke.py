"""Every command is asked for an answer, once, on one migrated ledger.

A command can be registered, documented, listed and still be broken: the argument
it needs is read before it exists, a helper is called with the wrong shape, and the
first person to find out is a user. This test builds the smallest legal argument
list each command accepts from the parser's own metadata, runs it, and requires an
answer - an exit code and a message - rather than an exception nobody planned for.

It is deliberately not a behaviour test: a refusal is a perfectly good answer here.
What it refuses to accept is a crash.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from tarekeep.cli.main import main
from tarekeep.errors import TarekeepError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AT = "2026-12-27T09:00:00+00:00"


def leaves(group: click.Group, prefix: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    """Every command that runs, with the group path that reaches it."""
    found: list[tuple[str, ...]] = []
    for name in sorted(group.commands):
        command = group.commands[name]
        path = (*prefix, name)
        if isinstance(command, click.Group):
            found.extend(leaves(command, path))
        else:
            found.append(path)
    return found


def a_value_for(  # noqa: PLR0911 - one branch per parameter kind it fills
    parameter: click.Parameter, workspace: Path
) -> str:
    """A value the parameter will accept, which is all this test needs of it."""
    kind = parameter.type
    if isinstance(kind, click.Choice):
        return str(next(iter(kind.choices)))
    if isinstance(kind, click.types.IntParamType | click.types.FloatParamType):
        return "1"
    if isinstance(kind, click.types.Path | click.types.File):
        return str(workspace / "file.csv")
    name = (parameter.name or "").lower()
    if "date" in name or name in {"on", "since", "until", "from", "to"}:
        return "2026-01-05"
    if "amount" in name or "cents" in name:
        return "1"
    if "quantity" in name or "counted" in name:
        return "1"
    return "X"


def minimal_argv(path: tuple[str, ...], command: click.Command, workspace: Path) -> list[str]:
    """The shortest argument list the parser will accept for this command."""
    argv = list(path)
    for parameter in command.params:
        if not isinstance(parameter, click.Option) or not parameter.required:
            continue
        argv.extend([parameter.opts[0], a_value_for(parameter, workspace)])
    for parameter in command.params:
        if isinstance(parameter, click.Argument) and parameter.required and parameter.nargs == 1:
            argv.append(a_value_for(parameter, workspace))
    return argv


def run_once(argv: list[str], workspace: Path) -> object:
    """Run one command inside its own directory, so a stray path writes nowhere near the repo."""
    ledger = workspace / "smoke.sqlite"
    arguments = [
        "--db",
        str(ledger),
        "--at",
        AT,
        "--actor",
        "Nadia Fouad",
        "--log-level",
        "critical",
        *argv,
    ]
    runner = CliRunner()
    with tempfile.TemporaryDirectory(dir=workspace) as scratch:
        previous = Path.cwd()
        os.chdir(scratch)
        try:
            return runner.invoke(main, arguments, catch_exceptions=True)
        finally:
            os.chdir(previous)


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A migrated ledger and an actor, so a command that reads data has some."""
    path = tmp_path_factory.mktemp("smoke")
    ledger = path / "smoke.sqlite"
    assert (
        CliRunner().invoke(main, ["--db", str(ledger), "--at", AT, "db", "migrate"]).exit_code == 0
    )
    assert (
        CliRunner()
        .invoke(main, ["--db", str(ledger), "--at", AT, "actors", "add", "Nadia Fouad"])
        .exit_code
        == 0
    )
    return path


def command_id(path: tuple[str, ...]) -> str:
    return " ".join(path)


@pytest.mark.parametrize("path", leaves(main), ids=command_id)
def test_every_command_answers_instead_of_crashing(path: tuple[str, ...], workspace: Path) -> None:
    command: click.Command = main
    for name in path:
        assert isinstance(command, click.Group)
        command = command.commands[name]
    argv = minimal_argv(path, command, workspace)
    result = run_once(argv, workspace)
    exception = getattr(result, "exception", None)
    if exception is not None:
        assert isinstance(exception, SystemExit | click.exceptions.Exit | TarekeepError), (
            f"{' '.join(path)} raised {type(exception).__name__}: {exception}"
        )
    assert getattr(result, "exit_code", None) in (0, 1, 2), (
        f"{' '.join(path)} exited {getattr(result, 'exit_code', None)}"
    )
    output = getattr(result, "output", "")
    assert "Traceback" not in output, f"{' '.join(path)} printed a traceback"


# `ledger metrics` speaks the Prometheus exposition format, which is a text format a
# scraper reads; there is no JSON payload behind it to promise.
NOT_JSON = {("ledger", "metrics")}


@pytest.mark.parametrize("path", leaves(main), ids=command_id)
def test_every_command_that_answers_says_it_in_json_when_asked(
    path: tuple[str, ...], workspace: Path
) -> None:
    """`--json` is a promise about the payload, and every command makes it.

    A command that answers in text and not in JSON breaks the one contract a script
    relies on. A refusal is not checked here: it has its own error payload.
    """
    command: click.Command = main
    for name in path:
        assert isinstance(command, click.Group)
        command = command.commands[name]
    if path in NOT_JSON:
        pytest.skip("the command answers in the Prometheus text format by design")
    argv = ["--json", *minimal_argv(path, command, workspace)]
    result = run_once(argv, workspace)
    if getattr(result, "exit_code", None) != 0:
        return
    output = getattr(result, "output", "")
    try:
        json.loads(output)
    except json.JSONDecodeError as error:  # pragma: no cover - the failure message
        raise AssertionError(f"{' '.join(path)} answered with non-JSON: {output[:200]}") from error
