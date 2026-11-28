"""Domain errors. Each carries a `user_message` that is safe to show to an AI client."""

from __future__ import annotations


class JoyoryError(Exception):
    """Base class for all Joyory errors."""

    user_message = "Unable to retrieve product information from Joyory right now."


class JoyoryUnavailableError(JoyoryError):
    """Joyory is unreachable or returned a server error."""

    user_message = "Joyory is temporarily unavailable. Please try again shortly."


class JoyoryTimeoutError(JoyoryUnavailableError):
    """Request to Joyory timed out."""

    user_message = "Joyory request timed out. Please try again."


class JoyoryAPIChangedError(JoyoryError):
    """Joyory rejected the request (4xx) or returned an unexpected shape."""

    user_message = "Joyory's API responded unexpectedly. The connector may need an update."


class JoyoryNotFoundError(JoyoryError):
    """The requested resource (product, reviews, ...) does not exist."""

    def __init__(self, resource: str) -> None:
        super().__init__(f"Not found: {resource}")
        self.resource = resource
        self.user_message = f"'{resource}' was not found on Joyory."


def friendly_message(exc: Exception) -> str:
    """User-facing message for any exception. Never leaks internal details."""
    if isinstance(exc, JoyoryError):
        return exc.user_message
    return JoyoryError.user_message
