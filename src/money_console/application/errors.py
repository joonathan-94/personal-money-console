from __future__ import annotations


class ApplicationError(Exception):
    """Base class for errors raised by application use cases."""


class ValidationError(ApplicationError):
    """Raised when input breaks a rule that involves more than one entity."""


class NotFoundError(ApplicationError):
    """Raised when a referenced entity does not exist."""


class ConflictError(ApplicationError):
    """Raised when an operation clashes with existing data."""


class NeedsConfirmationError(ApplicationError):
    """Raised instead of saving what looks like a mistake; nothing changed."""


class DatabaseUnavailableError(ApplicationError):
    """Raised when the local PostgreSQL instance cannot be reached."""


class OperationStoppedError(ApplicationError):
    """Raised when PostgreSQL is reachable but gave up on an operation; nothing changed."""


class ExternalRatesDisabledError(ApplicationError):
    """Raised when an external rate is requested but the feature is turned off."""


class FileAccessError(ApplicationError):
    """Raised when a file chosen by the user cannot be read or written."""


class ImportValidationError(ApplicationError):
    """Raised when a file to import or restore is invalid; nothing was changed."""
