"""The release script refuses a tag that would not describe its own tree.

Every case here is a release that has gone wrong somewhere else: a tree with a
change nobody committed, a number that did not move, a number already tagged, or
a red gate. The script's whole job is to say no to those, so each refusal is
tested against the same interface the command line uses.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("release", PROJECT_ROOT / "scripts" / "release.py")
assert SPEC is not None and SPEC.loader is not None
release_script = importlib.util.module_from_spec(SPEC)
sys.modules["release"] = release_script
SPEC.loader.exec_module(release_script)

PYPROJECT = 'version = "0.18.0"\n'
CHANGELOG = """# Changelog

## Unreleased

## 0.18.0

- Something worth releasing.

Duplication at this release: command similarity 43.4%.

## 0.17.0

- Older.
"""
DUPLICATION = "command similarity     43.4%\nduplicated blocks      0"


class FakeRunner:
    """A repository that answers the way the test needs, and records the calls."""

    def __init__(
        self,
        *,
        unstaged: int = 0,
        staged: int = 0,
        untracked: str = "",
        refresh: int = 0,
        head: str = "a" * 40,
        tag_points_at: str | None = None,
        tags: str = "v0.17.0",
        red_gates: tuple[str, ...] = (),
        duplication: str = DUPLICATION,
        tag_fails: bool = False,
    ) -> None:
        self.unstaged = unstaged
        self.staged = staged
        self.untracked = untracked
        self.refresh = refresh
        self.head = head
        self.tag_points_at = tag_points_at
        self.tags = tags
        self.red_gates = red_gates
        self.duplication = duplication
        self.tag_fails = tag_fails
        self.calls: list[list[str]] = []
        self.tag_message: str | None = None

    def __call__(
        self,
        command: object,
        root: object,
        input_text: str | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        tokens = list(command)  # type: ignore[call-overload]
        self.calls.append(tokens)
        answer = self._git_answer(tokens, input_text)
        if answer is None:
            answer = self._tool_answer(tokens)
        if answer is None:
            answer = self._gate_answer(tokens)
        if answer is None:
            raise AssertionError(f"unexpected command: {tokens}")
        return answer

    def _git_answer(  # noqa: PLR0911 - one return per git command shape it stands in for
        self, tokens: list[str], input_text: str | None
    ) -> subprocess.CompletedProcess[str] | None:
        """What git says, one shape at a time."""
        if tokens[:3] == ["git", "update-index", "--refresh"]:
            return subprocess.CompletedProcess(tokens, self.refresh, "", "")
        if tokens == ["git", "diff", "--quiet"]:
            return subprocess.CompletedProcess(tokens, self.unstaged, "", "")
        if tokens == ["git", "diff", "--cached", "--quiet"]:
            return subprocess.CompletedProcess(tokens, self.staged, "", "")
        if tokens[:2] == ["git", "ls-files"]:
            return subprocess.CompletedProcess(tokens, 0, self.untracked, "")
        if tokens[:3] == ["git", "rev-list", "-n"]:
            pointed = self.head if self.tag_points_at is None else self.tag_points_at
            return subprocess.CompletedProcess(tokens, 0, pointed + "\n", "")
        if tokens[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(tokens, 0, self.head + "\n", "")
        if tokens[:2] == ["git", "tag"] and tokens[2] == "--list":
            return subprocess.CompletedProcess(tokens, 0, self.tags, "")
        if tokens[:3] == ["git", "tag", "-a"]:
            self.tag_message = input_text
            if self.tag_fails:
                return subprocess.CompletedProcess(tokens, 1, "", "tag exists")
            return subprocess.CompletedProcess(tokens, 0, "", "")
        if tokens[:3] == ["git", "bundle", "create"]:
            return subprocess.CompletedProcess(tokens, 0, "", "")
        return None

    def _tool_answer(self, tokens: list[str]) -> subprocess.CompletedProcess[str] | None:
        """The two tools that are not gates: the report and the coverage summary."""
        if tokens[-1].endswith("duplication.py"):
            return subprocess.CompletedProcess(tokens, 0, self.duplication, "")
        if tokens[:3] == ["python", "-m", "coverage"]:
            return subprocess.CompletedProcess(tokens, 0, "TOTAL 96%\n", "")
        return None

    def _gate_answer(self, tokens: list[str]) -> subprocess.CompletedProcess[str] | None:
        """The test gate in its shards, and every other gate by its command."""
        if tokens[:3] == ["python", "-m", "pytest"]:
            if "tests" in self.red_gates:
                return subprocess.CompletedProcess(tokens, 1, "boom", "")
            return subprocess.CompletedProcess(tokens, 0, "340 passed in 4.00s\n", "")
        for gate in release_script.GATES:
            if tokens != list(gate.command):
                continue
            if gate.name in self.red_gates:
                return subprocess.CompletedProcess(tokens, 1, "boom", "")
            summary = "680 passed in 9.00s\n" if gate.name == "tests" else "ok\n"
            return subprocess.CompletedProcess(tokens, 0, summary, "")
        return None

    def tagged(self) -> list[list[str]]:
        return [call for call in self.calls if call[:3] == ["git", "tag", "-a"]]


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    # The test gate runs in shards over the repository's test files, so the fake
    # repository needs some: the sharding is about which files each call runs.
    tests = tmp_path / "tests"
    tests.mkdir()
    for name in ("test_one.py", "test_two.py", "test_three.py", "conftest.py"):
        (tests / name).write_text("def test_placeholder():\n    assert True\n", encoding="utf-8")
    return tmp_path


def test_a_changed_file_refuses_the_release_even_when_status_would_say_clean(
    repo: Path,
) -> None:
    """The guard asks git diff, not the text of git status.

    A stale stat cache is what makes `git status` call a changed file clean; the
    diff commands answer from the content, so the release is refused here even
    though nothing in the status output would have shown it.
    """
    runner = FakeRunner(unstaged=1)
    with pytest.raises(release_script.Refused, match="working tree has changes"):
        release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tagged() == []


def test_a_change_that_keeps_size_and_date_refuses_the_release(repo: Path) -> None:
    """The contents are read, not only the cache that remembers their dates."""

    def git(*command: str) -> None:
        assert release_script.run(["git", *command], repo).returncode == 0

    git("init", "-q", ".")
    git("config", "user.email", "desk@example.com")
    git("config", "user.name", "Desk")
    git("config", "core.autocrlf", "false")
    # Linux also keeps a change time, which gives the edit away once a second has passed.
    git("config", "core.trustctime", "false")
    target = repo / "notes.txt"
    target.write_bytes(b"one\n")
    # Older than the index, so git has no reason of its own to read the file again.
    os.utime(target, (1_700_000_000, 1_700_000_000))
    git("add", ".")
    git("commit", "-q", "-m", "first")
    target.write_bytes(b"two\n")
    os.utime(target, (1_700_000_000, 1_700_000_000))
    with pytest.raises(release_script.Refused, match=r"working tree has changes: notes\.txt"):
        release_script.release("0.18.0", root=repo)


def test_a_staged_change_refuses_the_release(repo: Path) -> None:
    runner = FakeRunner(staged=1)
    with pytest.raises(release_script.Refused, match="index has staged changes"):
        release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tagged() == []


def test_an_untracked_file_refuses_the_release(repo: Path) -> None:
    runner = FakeRunner(untracked="notes.md\n")
    with pytest.raises(release_script.Refused, match="untracked files"):
        release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tagged() == []


def test_a_failing_refresh_is_not_treated_as_a_clean_tree(repo: Path) -> None:
    runner = FakeRunner(refresh=128)
    with pytest.raises(release_script.Refused, match="update-index"):
        release_script.release("0.18.0", root=repo, run_command=runner)


def test_a_package_number_that_did_not_move_refuses_the_release(repo: Path) -> None:
    (repo / "pyproject.toml").write_text('version = "0.17.0"\n', encoding="utf-8")
    with pytest.raises(release_script.Refused, match=r"pyproject\.toml declares 0\.17\.0"):
        release_script.release("0.18.0", root=repo, run_command=FakeRunner())


def test_a_changelog_whose_newest_release_is_older_refuses_the_release(repo: Path) -> None:
    changelog = CHANGELOG.replace("## 0.18.0", "## 0.17.5")
    (repo / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    with pytest.raises(release_script.Refused, match=r"newest changelog release is 0\.17\.5"):
        release_script.release("0.18.0", root=repo, run_command=FakeRunner())


def test_a_number_that_is_already_tagged_refuses_the_release(repo: Path) -> None:
    runner = FakeRunner(tags="v0.17.0 v0.18.0")
    with pytest.raises(release_script.Refused, match=r"v0\.18\.0 already exists"):
        release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tagged() == []


@pytest.mark.parametrize("gate", ["tests", "lint", "format", "types", "security"])
def test_every_gate_is_blocking(repo: Path, gate: str) -> None:
    runner = FakeRunner(red_gates=(gate,))
    with pytest.raises(release_script.Refused, match=f"gate '{gate}' is red"):
        release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tagged() == []


def test_a_dry_run_checks_everything_and_creates_no_tag(repo: Path) -> None:
    runner = FakeRunner()
    log = release_script.release("0.18.0", dry_run=True, root=repo, run_command=runner)
    assert runner.tagged() == []
    assert "dry run: v0.18.0 not created" in log
    assert any(line.startswith("gate tests:") and "green" in line for line in log)


def test_a_green_release_tags_with_the_numbers_it_measured(repo: Path) -> None:
    runner = FakeRunner()
    log = release_script.release("0.18.0", root=repo, run_command=runner)
    assert any(line.startswith("tagged v0.18.0 at ") for line in log)
    assert any(line.startswith("bundle: ") for line in log)
    assert runner.tag_message is not None
    assert runner.tag_message.startswith("Tarekeep 0.18.0: Something worth releasing\n")
    assert "command similarity     43.4%" in runner.tag_message
    assert "## Unreleased" not in runner.tag_message


def test_the_tag_message_carries_only_the_release_it_names() -> None:
    message = release_script.tag_message(CHANGELOG, "0.18.0", DUPLICATION)
    assert "Older." not in message
    assert "Tarekeep 0.18.0: Something worth releasing" in message


def test_the_script_is_the_only_route_to_a_tag() -> None:
    """CI runs the gates, so nothing else in the tree may create a tag."""
    workflows = PROJECT_ROOT / ".github" / "workflows"
    offenders = [
        path.name
        for path in workflows.glob("*.yml")
        if "git tag -a" in path.read_text(encoding="utf-8")
        and "scripts/release.py" not in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"these workflows make a tag by hand: {offenders}"


def test_the_tag_records_how_many_cases_it_ran(repo: Path) -> None:
    """The count is in the tag so a release that lost cases is visible from outside."""
    runner = FakeRunner()
    release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tag_message is not None
    expected = 340 * release_script.TESTS_SHARDS  # the sum of the shard summaries
    assert f"Tests at this release: {expected}." in runner.tag_message


def test_a_release_with_no_test_summary_still_tags(repo: Path) -> None:
    """An unreadable summary is not a reason to refuse; the count is left out."""

    class Quiet(FakeRunner):
        def __call__(
            self,
            command: object,
            root: object,
            input_text: str | None = None,
            env: dict[str, str] | None = None,
        ) -> subprocess.CompletedProcess[str]:
            result = super().__call__(command, root, input_text, env)
            tokens = cast("list[str]", command)
            if tokens[:3] == ["python", "-m", "pytest"]:
                return subprocess.CompletedProcess(tokens, 0, "", "")
            return result

    runner = Quiet()
    release_script.release("0.18.0", root=repo, run_command=runner)
    assert runner.tag_message is not None
    assert "Tests at this release" not in runner.tag_message


def test_a_tag_that_does_not_point_at_the_tested_commit_is_refused(repo: Path) -> None:
    """A tag on another commit says the gates passed on a tree nobody tested."""
    runner = FakeRunner(head="b" * 40, tag_points_at="c" * 40)
    with pytest.raises(release_script.Refused, match="points at cccc"):
        release_script.release("0.18.0", root=repo, run_command=runner)


def recorded(
    repo: Path, *, head: str, moment: datetime, codes: dict[str, int] | None = None
) -> None:
    """Write the gate log the way a set of gate runs would have left it."""
    codes = codes or {}
    results = [
        release_script.GateResult(gate.name, gate.command, codes.get(gate.name, 0))
        for gate in release_script.GATES
    ]
    release_script.write_gate_log(repo, head=head, results=results, now=moment)


def test_tagging_from_a_log_that_does_not_exist_is_refused(repo: Path) -> None:
    with pytest.raises(release_script.Refused, match="no gate log"):
        release_script.release("0.18.0", tag_only=True, root=repo, run_command=FakeRunner())


def test_a_log_from_another_commit_is_refused(repo: Path) -> None:
    """The failure this exists for: a green run on a tree that is not this one."""
    moment = datetime.now(timezone.utc)
    recorded(repo, head="b" * 40, moment=moment)
    runner = FakeRunner()
    with pytest.raises(release_script.Refused, match="not the commit being tagged"):
        release_script.release("0.18.0", tag_only=True, root=repo, run_command=runner, now=moment)
    assert runner.tagged() == []


def test_a_stale_log_is_refused(repo: Path) -> None:
    written = datetime.now(timezone.utc) - timedelta(minutes=45)
    recorded(repo, head="a" * 40, moment=written)
    with pytest.raises(release_script.Refused, match="minutes old"):
        release_script.release(
            "0.18.0",
            tag_only=True,
            root=repo,
            run_command=FakeRunner(),
            now=datetime.now(timezone.utc),
        )


def test_a_log_missing_a_gate_is_refused(repo: Path) -> None:
    moment = datetime.now(timezone.utc)
    results = [
        release_script.GateResult("lint", ("ruff", "check", "."), 0),
    ]
    release_script.write_gate_log(repo, head="a" * 40, results=results, now=moment)
    with pytest.raises(release_script.Refused, match="never ran for this commit"):
        release_script.release(
            "0.18.0", tag_only=True, root=repo, run_command=FakeRunner(), now=moment
        )


def test_a_log_edited_by_hand_does_not_read_as_green(repo: Path) -> None:
    moment = datetime.now(timezone.utc)
    recorded(repo, head="a" * 40, moment=moment, codes={"tests": 1})
    path = release_script.gate_log_path(repo)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["gates"][0]["code"] = 0
    path.write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(release_script.Refused, match="does not match its own hash"):
        release_script.release(
            "0.18.0", tag_only=True, root=repo, run_command=FakeRunner(), now=moment
        )


def test_a_fresh_log_for_this_commit_is_what_tagging_uses(repo: Path) -> None:
    moment = datetime.now(timezone.utc)
    recorded(repo, head="a" * 40, moment=moment)
    runner = FakeRunner()
    log = release_script.release("0.18.0", tag_only=True, root=repo, run_command=runner, now=moment)
    assert any(line.startswith("gates: taken from the log") for line in log)
    assert len(runner.tagged()) == 1


def test_running_the_gates_records_them_for_this_commit(repo: Path) -> None:
    runner = FakeRunner()
    release_script.release("0.18.0", dry_run=True, root=repo, run_command=runner)
    body = json.loads(release_script.gate_log_path(repo).read_text(encoding="utf-8"))
    assert body["head"] == "a" * 40
    assert [entry["name"] for entry in body["gates"]] == [
        gate.name for gate in release_script.GATES
    ]
    assert all(entry["code"] == 0 for entry in body["gates"])


def test_a_batch_of_gates_is_recorded_and_the_rest_stay_to_run(repo: Path) -> None:
    """The test gate alone is a minute: it can be one call, the rest another."""
    moment = datetime.now(timezone.utc)
    lines = release_script.record_gates(["tests"], root=repo, run_command=FakeRunner(), now=moment)
    assert any(line == "recorded: tests" for line in lines)
    assert any("still to run:" in line for line in lines)
    body = json.loads(release_script.gate_log_path(repo).read_text(encoding="utf-8"))
    assert [entry["name"] for entry in body["gates"]] == ["tests"]


def test_a_batch_for_another_commit_does_not_mix_with_the_old_log(repo: Path) -> None:
    moment = datetime.now(timezone.utc)
    recorded(repo, head="b" * 40, moment=moment)
    release_script.record_gates(["lint"], root=repo, run_command=FakeRunner(), now=moment)
    body = json.loads(release_script.gate_log_path(repo).read_text(encoding="utf-8"))
    assert body["head"] == "a" * 40
    assert [entry["name"] for entry in body["gates"]] == ["lint"]


def test_batches_together_make_a_complete_log_that_can_be_tagged(repo: Path) -> None:
    moment = datetime.now(timezone.utc)
    runner = FakeRunner()
    release_script.record_gates(["tests"], root=repo, run_command=runner, now=moment)
    release_script.record_gates(
        ["lint", "format", "command-reference", "security", "types"],
        root=repo,
        run_command=runner,
        now=moment,
    )
    log = release_script.release("0.18.0", tag_only=True, root=repo, run_command=runner, now=moment)
    assert any(line.startswith("tagged v0.18.0") for line in log)


def test_a_gate_name_that_does_not_exist_is_refused(repo: Path) -> None:
    with pytest.raises(release_script.Refused, match="no such gate"):
        release_script.record_gates(["pylint"], root=repo, run_command=FakeRunner())


def test_the_command_line_runs_one_gate_and_records_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The option has to parse, not only the function behind it.

    The recording function is replaced rather than the subprocess runner: ``main``
    binds the real runner as a default argument when the module is imported, so a test
    that patched ``run`` would start a real pytest from inside pytest.
    """
    seen: list[list[str]] = []

    def record(names: list[str]) -> list[str]:
        seen.append(list(names))
        return []

    monkeypatch.setattr(release_script, "record_gates", record)
    assert release_script.main(["0.18.0", "--gate", "tests"]) == 0
    assert seen == [["tests"]]
