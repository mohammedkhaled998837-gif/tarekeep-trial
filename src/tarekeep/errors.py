"""Typed failures with stable codes and the one exit-status contract.

Every failure the tool raises on purpose derives from :class:`TarekeepError`,
carries a machine-stable ``code``, and knows which exit status it maps to:

``0`` the question was answered, ``1`` the answer is negative or partial,
``2`` the input or environment could not be used.
"""

from __future__ import annotations

from typing import Any

EXIT_ANSWERED = 0
EXIT_NEGATIVE = 1
EXIT_UNUSABLE = 2


class TarekeepError(Exception):
    """Base class for failures the command layer knows how to report."""

    code = "internal.error"
    exit_status = EXIT_UNUSABLE

    def __init__(self, message: str, *, code: str | None = None, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details: dict[str, Any] = dict(details)

    def as_payload(self) -> dict[str, Any]:
        """The JSON body written to stdout when ``--json`` is in force."""
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return {"error": body}

    def as_line(self) -> str:
        """The single stderr line written when the caller asked for text."""
        return f"error {self.code}: {self.message}"


class InputError(TarekeepError):
    """The caller supplied something the tool cannot interpret."""

    code = "input.invalid"
    exit_status = EXIT_UNUSABLE


class NotFoundError(InputError):
    """A reference in the request does not resolve to a stored record."""

    code = "input.not_found"


class ConflictError(InputError):
    """A record with the same natural key already exists."""

    code = "input.conflict"


class StoreError(TarekeepError):
    """The database could not be opened, migrated or written."""

    code = "store.failure"


class RuleViolation(TarekeepError):
    """The request is well-formed but breaks a domain rule."""

    code = "rule.violated"
    exit_status = EXIT_NEGATIVE


class PartialAnswer(TarekeepError):
    """Part of the request was applied or answered and part was refused."""

    code = "answer.partial"
    exit_status = EXIT_NEGATIVE


def exit_status_for(error: BaseException) -> int:
    """The process exit status for an error, defaulting to unusable input."""
    if isinstance(error, TarekeepError):
        return error.exit_status
    return EXIT_UNUSABLE
