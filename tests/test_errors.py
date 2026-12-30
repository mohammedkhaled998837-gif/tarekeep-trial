"""Error codes, payloads and exit statuses."""

from __future__ import annotations

import pytest

from tarekeep.errors import (
    EXIT_NEGATIVE,
    EXIT_UNUSABLE,
    ConflictError,
    InputError,
    NotFoundError,
    PartialAnswer,
    RuleViolation,
    StoreError,
    TarekeepError,
    exit_status_for,
)


def test_payload_carries_code_and_message() -> None:
    error = RuleViolation("container is not available", container="ctr-000001")
    assert error.as_payload() == {
        "error": {
            "code": "rule.violated",
            "message": "container is not available",
            "details": {"container": "ctr-000001"},
        }
    }


def test_payload_omits_empty_details() -> None:
    assert InputError("bad input").as_payload() == {
        "error": {"code": "input.invalid", "message": "bad input"}
    }


def test_code_can_be_narrowed_per_raise() -> None:
    error = InputError("nope", code="input.invalid_amount", field="deposit")
    assert error.code == "input.invalid_amount"
    assert error.details == {"field": "deposit"}


def test_stderr_line_names_the_code() -> None:
    assert NotFoundError("no such party").as_line() == "error input.not_found: no such party"


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (InputError("x"), EXIT_UNUSABLE),
        (NotFoundError("x"), EXIT_UNUSABLE),
        (ConflictError("x"), EXIT_UNUSABLE),
        (StoreError("x"), EXIT_UNUSABLE),
        (RuleViolation("x"), EXIT_NEGATIVE),
        (PartialAnswer("x"), EXIT_NEGATIVE),
    ],
)
def test_exit_status_per_family(error: TarekeepError, expected: int) -> None:
    assert exit_status_for(error) == expected


def test_unexpected_errors_map_to_unusable() -> None:
    assert exit_status_for(RuntimeError("boom")) == EXIT_UNUSABLE


def test_error_families_are_distinct() -> None:
    assert not isinstance(RuleViolation("x"), InputError)
    assert isinstance(NotFoundError("x"), InputError)
