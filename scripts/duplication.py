"""Measure duplication, separating designed consistency from copied code.

Two numbers move in opposite directions when a command layer is designed well:

* similarity between command bodies and between sibling functions goes UP,
  because handlers that follow one shape look alike on purpose;
* duplicated filtered lines and duplicated blocks go DOWN, because the shared
  work was actually factored out.

So this report prints both, and only the second is a target. Standard library
only, no dependency, so it runs anywhere the package runs.

    python scripts/duplication.py            # text report
    python scripts/duplication.py --json     # the same numbers, for a log
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

SOURCE = Path("src/tarekeep")
BLOCK_LINES = 6
MIN_PAIR = 2


@dataclass(frozen=True)
class Function:
    """One function, with the lines it actually executes."""

    module: str
    name: str
    is_command: bool
    body: tuple[str, ...]


def functions(root: Path) -> list[Function]:
    """Every function in the package, with a normalised body for comparison."""
    found: list[Function] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        lines = path.read_text(encoding="utf-8").splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            start = node.body[0].lineno - 1
            body = tuple(
                line.strip()
                for line in lines[start : node.end_lineno]
                if line.strip() and not line.strip().startswith("#")
            )
            if not body:
                continue
            found.append(
                Function(
                    module=str(path),
                    name=node.name,
                    is_command=_is_command(node),
                    body=body,
                )
            )
    return found


def _is_command(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether a decorator chain marks this function as a CLI command."""
    for decorator in node.decorator_list:
        text = ast.unparse(decorator)
        if ".command(" in text or text.endswith(".command") or "click.command" in text:
            return True
    return False


def _similarity(left: tuple[str, ...], right: tuple[str, ...]) -> float:
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def _mean_pairwise(bodies: list[tuple[str, ...]], *, top: int = 3) -> float:
    """The mean of each body's closest neighbours, which is what a reviewer sees."""
    if len(bodies) < MIN_PAIR:
        return 0.0
    scores: list[float] = []
    for index, body in enumerate(bodies):
        others = [
            _similarity(body, other) for position, other in enumerate(bodies) if position != index
        ]
        others.sort(reverse=True)
        scores.append(sum(others[:top]) / min(top, len(others)))
    return round(100 * sum(scores) / len(scores), 1)


def command_similarity(items: list[Function]) -> float:
    """How alike the CLI command bodies are. Rises when the layer is consistent."""
    return _mean_pairwise([item.body for item in items if item.is_command])


def sibling_similarity(items: list[Function]) -> float:
    """How alike functions in the same module are. Rises with a shared shape."""
    by_module: dict[str, list[tuple[str, ...]]] = {}
    for item in items:
        by_module.setdefault(item.module, []).append(item.body)
    per_module = [_mean_pairwise(bodies) for bodies in by_module.values() if len(bodies) > 1]
    return round(sum(per_module) / len(per_module), 1) if per_module else 0.0


def _statements(root: Path) -> list[str]:
    """Every executable statement, normalised, tagged with the file it came from.

    Statements, not lines: a signature split over six lines and a call site that
    names its arguments are consistency, and counting them as duplication is how
    a well-factored command layer reads as a copied one. ``ast.unparse`` gives the
    same text for the same statement however it was laid out.
    """
    kept: list[str] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if not isinstance(body, list):
                continue
            for statement in body:
                if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
                    continue
                if isinstance(statement, ast.Import | ast.ImportFrom):
                    continue
                text = " ".join(ast.unparse(statement).split())
                kept.append(f"{path}:{text}")
    return kept


def duplicated_blocks(root: Path) -> tuple[int, float]:
    """Windows of logic repeated in more than one place, and their share of statements."""
    lines = _statements(root)
    if len(lines) < BLOCK_LINES:
        return 0, 0.0
    windows: dict[tuple[str, ...], set[str]] = {}
    for index in range(len(lines) - BLOCK_LINES + 1):
        window = tuple(line.split(":", 1)[1] for line in lines[index : index + BLOCK_LINES])
        origin = lines[index].split(":", 1)[0]
        windows.setdefault(window, set()).add(origin)
    repeated = [window for window, origins in windows.items() if len(origins) > 1]
    duplicated = sum(len(window) for window in repeated)
    return len(repeated), round(100 * duplicated / len(lines), 1)


def report(root: Path = SOURCE) -> dict[str, object]:
    """Every number this script measures, as one payload."""
    items = functions(root)
    blocks, share = duplicated_blocks(root)
    return {
        "functions": len(items),
        "commands": sum(1 for item in items if item.is_command),
        "command_similarity": command_similarity(items),
        "sibling_similarity": sibling_similarity(items),
        "duplicated_blocks": blocks,
        "duplicated_line_share": share,
        "statements": len(_statements(root)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the payload")
    arguments = parser.parse_args(argv)
    payload = report()
    if arguments.json:
        json.dump(payload, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    sys.stdout.write(
        f"functions              {payload['functions']} ({payload['commands']} commands)\n"
        f"command similarity     {payload['command_similarity']}%\n"
        f"sibling similarity     {payload['sibling_similarity']}%\n"
        f"duplicated blocks      {payload['duplicated_blocks']}\n"
        f"duplicated share       {payload['duplicated_line_share']}% of statements\n"
        f"statements             {payload['statements']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
