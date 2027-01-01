"""The one way a release tag is made.

A tag is a promise that the tree at that commit is the thing described: the
number in the package, the number at the top of the changelog, and a build whose
gates were green. Doing it by hand means doing four checks from memory at the
moment nobody wants to slow down, so the checks live here and the tag is refused
unless every one of them passes.

    python scripts/release.py 0.18.0 --dry-run   # every check, no tag
    python scripts/release.py 0.18.0             # the tag

A tag is never moved or remade. A release that went out wrong is fixed by the
next release, and the changelog records what happened.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:  # a script, not a package: it imports its sibling by name
    sys.path.insert(0, _SCRIPT_DIR)

import release_gates as _gates  # noqa: E402
import release_log as _log  # noqa: E402
from release_gates import (  # noqa: E402
    GATES,
    Gate,
    Refused,
    Runner,
    head_of,
    read_gate_log,
    record_gates,
    run,
    run_the_gates,
    write_gate_log,
)

require_recorded_gates = _log.require_recorded_gates

# The lists the workflows are held to live with the gates; they are re-exported here
# because the release script is the module every caller already loads by path.
CI_ONLY_GATES = _gates.CI_ONLY_GATES
RECORDED_EXCEPTIONS = _gates.RECORDED_EXCEPTIONS
GateResult = _gates.GateResult
RELEASE_SETUP_STEPS = _gates.RELEASE_SETUP_STEPS
gate_log_path = _log.gate_log_path
TESTS_SHARDS = _gates.TESTS_SHARDS
test_shards = _gates.test_shards
fingerprint = _log.fingerprint
count_passed = _gates.count_passed

HEADING = re.compile(r"^## \[?(?P<version>\d+\.\d+\.\d+)\]?", re.MULTILINE)
# Windows refuses a command line that names every file at once.
HASH_BATCH = 64
DECLARED = re.compile(r'^version = "(?P<version>[^"]+)"', re.MULTILINE)


def tag_name(version: str) -> str:
    return f"v{version}"


def require_clean_tree(
    *, refresh_code: int, unstaged_code: int, staged_code: int, untracked: str
) -> None:
    """An uncommitted change is not in the tag, however green the gates were.

    The question is asked with ``git diff`` rather than by reading the text of
    ``git status``: status is a report built on a cached file stat, and a stale
    cache can call a changed file clean. ``git update-index --refresh`` clears the
    cache first, and the two diff commands answer for the working tree and the
    index separately - each exits non-zero when there is something there.
    """
    problems: list[str] = []
    if unstaged_code != 0:
        problems.append("the working tree has changes")
    if staged_code != 0:
        problems.append("the index has staged changes")
    if untracked.strip():
        problems.append("there are untracked files")
    if problems:
        listed = ", ".join(untracked.split()) if untracked.strip() else "see git diff"
        raise Refused(f"{'; '.join(problems)}: {listed}")
    if refresh_code not in (0, 1):  # 1 means it refreshed something, not a failure
        raise Refused(f"git update-index --refresh failed with status {refresh_code}")


def rewritten_paths(root: Path, run_command: Runner) -> list[str]:
    """Tracked files whose contents differ from the index, whatever their dates say.

    An edit that keeps a file's size and timestamp survives an index refresh, so git is
    asked to hash the files as it would when adding them.
    """
    listing = run_command(["git", "ls-files", "--stage", "-z"], root)
    if listing.returncode != 0:
        raise Refused(f"git ls-files failed:\n{listing.stderr}")
    tracked: dict[str, str] = {}
    for row in listing.stdout.split("\0"):
        if row.startswith("100"):
            metadata, path = row.split("\t", 1)
            tracked[path] = metadata.split()[1]
    paths = list(tracked)
    changed: list[str] = []
    for offset in range(0, len(paths), HASH_BATCH):
        batch = paths[offset : offset + HASH_BATCH]
        hashed = run_command(["git", "hash-object", "--", *batch], root)
        digests = hashed.stdout.split()
        if hashed.returncode != 0 or len(digests) != len(batch):
            raise Refused(f"git hash-object failed:\n{hashed.stderr}")
        changed.extend(
            path for path, digest in zip(batch, digests, strict=True) if digest != tracked[path]
        )
    return changed


def require_versions(pyproject: str, changelog: str, version: str) -> None:
    """The package number and the newest changelog heading are the release."""
    declared = DECLARED.search(pyproject)
    if declared is None or declared.group("version") != version:
        found = None if declared is None else declared.group("version")
        raise Refused(f"pyproject.toml declares {found}, not {version}")
    released = HEADING.search(changelog)
    if released is None or released.group("version") != version:
        found = None if released is None else released.group("version")
        raise Refused(f"the newest changelog release is {found}, not {version}")


def require_new_tag(existing: str, tag: str) -> None:
    """A tag that exists is a released number: it is never moved or remade."""
    if tag in existing.split():
        raise Refused(f"{tag} already exists; release the next number instead")


def changelog_section(changelog: str, version: str) -> str:
    """The lines the release itself wrote, without the heading."""
    lines = changelog.splitlines()
    collected: list[str] = []
    inside = False
    for line in lines:
        if HEADING.fullmatch(line.strip()) or line.strip() == "## Unreleased":
            if inside:
                break
            inside = line.strip().startswith(f"## {version}") or line.strip().startswith(
                f"## [{version}]"
            )
            continue
        if inside:
            collected.append(line)
    return "\n".join(collected).strip()


def tag_message(changelog: str, version: str, duplication: str, tests: int | None = None) -> str:
    """What the tag says: the release, its numbers, and what was measured."""
    body = changelog_section(changelog, version)
    title = f"Tarekeep {version}"
    first = next((line.strip("- ").strip() for line in body.splitlines() if line.strip()), "")
    if first:
        title = f"{title}: {first.rstrip('.')}"
    lines = [title, "", "Duplication at this release:", duplication.strip()]
    if tests is not None:
        lines.extend(["", f"Tests at this release: {tests}."])
    return "\n".join(lines) + "\n"


def duplication_report(root: Path, run_command: Runner) -> str:
    """The measured duplication lines, taken from the repository's own script."""
    result = run_command([sys.executable, "scripts/duplication.py"], root)
    if result.returncode != 0:
        raise Refused(f"the duplication report failed:\n{result.stdout}{result.stderr}")
    wanted = ("command similarity", "sibling similarity", "duplicated blocks", "duplicated share")
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith(wanted)]
    return "\n".join(lines)


def release(
    version: str,
    *,
    dry_run: bool = False,
    tag_only: bool = False,
    gates: Sequence[Gate] = GATES,
    root: Path = PROJECT_ROOT,
    run_command: Runner = run,
    now: datetime | None = None,
) -> list[str]:
    """Check everything, then tag. Returns the lines to show the operator.

    The gates may have been run over several calls, which is what the log inside
    ``.git`` is for: ``tag_only`` reads it instead of running them again, and refuses
    it unless it names this commit, is at most half an hour old, carries every gate,
    and hashes to itself. Nothing about the gates is relaxed either way - the same
    commands, the same numbers, in one call or five.
    """
    log: list[str] = []
    refresh = run_command(["git", "update-index", "--refresh"], root)
    unstaged = run_command(["git", "diff", "--quiet"], root)
    staged = run_command(["git", "diff", "--cached", "--quiet"], root)
    untracked = run_command(["git", "ls-files", "--others", "--exclude-standard"], root)
    if untracked.returncode != 0:
        raise Refused(f"git ls-files failed:\n{untracked.stderr}")
    require_clean_tree(
        refresh_code=refresh.returncode,
        unstaged_code=unstaged.returncode,
        staged_code=staged.returncode,
        untracked=untracked.stdout,
    )
    rewritten = rewritten_paths(root, run_command)
    if rewritten:
        raise Refused(f"the working tree has changes: {', '.join(rewritten)}")
    log.append("tree: clean")

    require_versions(
        (root / "pyproject.toml").read_text(encoding="utf-8"),
        (root / "CHANGELOG.md").read_text(encoding="utf-8"),
        version,
    )
    log.append(f"versions: pyproject and changelog both say {version}")

    existing = run_command(["git", "tag", "--list"], root)
    if existing.returncode != 0:
        raise Refused(f"git tag --list failed:\n{existing.stderr}")
    tag = tag_name(version)
    require_new_tag(existing.stdout, tag)
    log.append(f"tag: {tag} is new")

    moment = datetime.now(timezone.utc) if now is None else now
    head = head_of(root, run_command)
    tests: int | None = None
    if tag_only:
        log.append(f"gates: taken from the log for {head[:12]}")
    else:
        results, tests = run_the_gates(gates, root, run_command, log)
        write_gate_log(root, head=head, results=results, now=moment)
        log.append(f"gates: recorded for {head[:12]}")

    # The log is the only thing the tag trusts, so it is read back and checked even
    # when this same call wrote it: a tag made from a log for another commit is a tag
    # that says the tests passed on a tree nobody tested.
    require_recorded_gates(read_gate_log(root), head=head, gates=gates, now=moment)

    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    message = tag_message(changelog, version, duplication_report(root, run_command), tests)
    log.append("message: built from the changelog section and the duplication report")

    if dry_run:
        log.append(f"dry run: {tag} not created")
        return log

    tagged = run_command(["git", "tag", "-a", tag, "-F", "-"], root, message)
    if tagged.returncode != 0:
        raise Refused(f"git tag failed:\n{tagged.stderr}")
    # The tag has to name the commit the gates ran on. A tag made against another
    # commit is the worst kind of release: it says the tests passed on a tree nobody
    # tested. A tag is never moved, so this is reported, not repaired.
    at_tag = run_command(["git", "rev-list", "-n", "1", tag], root)
    at_head = run_command(["git", "rev-parse", "HEAD"], root)
    if at_tag.stdout.strip() != at_head.stdout.strip():
        raise Refused(
            f"{tag} points at {at_tag.stdout.strip() or 'nothing'}, "
            f"not the HEAD the gates ran on ({at_head.stdout.strip()}). "
            "A tag is never moved: release the next number and say what happened."
        )
    log.append(f"tagged {tag} at {at_head.stdout.strip()[:12]}")

    # The whole history in one file: the price of the repository is measured from
    # every revision of every file, which a working copy does not carry.
    bundle = Path(tempfile.gettempdir()) / f"{root.name}.bundle"
    packed = run_command(["git", "bundle", "create", str(bundle), "--all"], root)
    if packed.returncode != 0:
        raise Refused(f"git bundle failed:\n{packed.stderr}")
    size = bundle.stat().st_size if bundle.exists() else 0
    log.append(f"bundle: {bundle} ({size // 1024} KiB)")
    return log


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make a release tag, once every check passes.")
    parser.add_argument("version", help="the version to release, for example 0.18.0")
    parser.add_argument("--dry-run", action="store_true", help="run every check, create no tag")
    parser.add_argument(
        "--tag-only",
        action="store_true",
        help="use the recorded gates for this commit instead of running them again",
    )
    parser.add_argument(
        "--gate",
        dest="gates",
        action="append",
        default=[],
        help="run one gate and record it, instead of running every gate and tagging",
    )
    arguments = parser.parse_args(argv)
    try:
        if arguments.gates:
            for line in record_gates(arguments.gates):
                print(line)
            return 0
        for line in release(
            arguments.version, dry_run=arguments.dry_run, tag_only=arguments.tag_only
        ):
            print(line)
    except Refused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
