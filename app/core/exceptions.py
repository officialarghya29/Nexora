"""Explicit exception hierarchy for the pipeline."""

from __future__ import annotations

from typing import Any


class NexoraError(Exception):
    """Base class for all application errors."""

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        return {"error": self.__class__.__name__, "message": self.message, **self.details}


class ConfigurationError(NexoraError):
    pass


class SourceConfigError(ConfigurationError):
    pass


class IngestionError(NexoraError):
    pass


class FetchError(IngestionError):
    """A network/HTTP failure for a single source or page."""

    def __init__(self, message: str, url: str | None = None, status: int | None = None,
                 attempts: int = 0, **details: Any) -> None:
        super().__init__(message, url=url, status=status, attempts=attempts, **details)
        self.url = url


class ParseError(IngestionError):
    pass


class ProcessingError(NexoraError):
    pass


class LLMError(NexoraError):
    """Any failure talking to or parsing the LLM provider."""


class LLMResponseError(LLMError):
    """The provider responded, but the response was not usable."""


class VerificationError(NexoraError):
    pass


class PersistenceError(NexoraError):
    pass


class PipelineError(NexoraError):
    """A critical pipeline stage failed and no edition may be published."""
