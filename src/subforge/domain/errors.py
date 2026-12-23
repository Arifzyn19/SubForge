from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SubforgeError(Exception):
    """Base application error with a stable exit code."""

    message: str
    exit_code: int = 1

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


class ConfigError(SubforgeError):
    def __init__(self, message: str):
        super().__init__(message=message, exit_code=2)


class InputMediaError(SubforgeError):
    def __init__(self, message: str):
        super().__init__(message=message, exit_code=3)


class DependencyError(SubforgeError):
    def __init__(self, message: str):
        super().__init__(message=message, exit_code=4)


class ModelError(SubforgeError):
    def __init__(self, message: str):
        super().__init__(message=message, exit_code=5)


class TranslationOutputError(ModelError):
    """Malformed model output that may be retried within a configured limit."""


class JobError(SubforgeError):
    def __init__(self, message: str):
        super().__init__(message=message, exit_code=6)


class CancelledError(SubforgeError):
    def __init__(self, message: str = "Job cancelled"):
        super().__init__(message=message, exit_code=7)


class ResourceError(SubforgeError):
    def __init__(self, message: str):
        super().__init__(message=message, exit_code=8)
