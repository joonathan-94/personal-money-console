from __future__ import annotations

import logging
import traceback

from money_console.application.errors import ApplicationError
from money_console.application.ports import RateProviderError
from money_console.config.settings import SettingsError
from money_console.domain.enums import DomainError
from money_console.presentation.formatting import InputError

logger = logging.getLogger(__name__)

EXPECTED_ERRORS = (ApplicationError, DomainError, RateProviderError, SettingsError, InputError)


def error_message(exc: BaseException) -> str:
    """Return the text to show the user, logging the errors nobody anticipated."""
    if isinstance(exc, EXPECTED_ERRORS):
        return str(exc)
    log_unexpected_error(exc)
    return "Ocurrió un error inesperado. Los detalles técnicos quedaron en el registro (app.log)."


def log_unexpected_error(exc: BaseException) -> None:
    """Log type and location only: messages may contain personal financial data."""
    frames = "".join(traceback.format_tb(exc.__traceback__))
    logger.error("Unexpected %s\n%s", type(exc).__name__, frames)
