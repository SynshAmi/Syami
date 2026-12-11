"""Logging configuration for Syami processes (D-023, CODING_RULES §4.1).

At the default INFO level, Syami's own log messages contain counts, ids and
states, never document text, query text or full file paths. Messages that
include paths are emitted at DEBUG level only.
"""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from syami.infrastructure.runtime.paths import resolve_paths

LOG_FILENAME = "syami.log"
MAX_LOG_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 3


def configure_logging(
    level: int = logging.INFO,
    logs_dir: Path | None = None,
) -> Path:
    """Send Syami's log, and every other library's warnings, to a size-capped rotating log file.

    The handler sits on the root logger, so a third-party warning (a PDF parser's "EOF marker not found") is
    written to the file instead of reaching the conversation through Python's last-resort handler, which prints
    to stderr when no handler is configured. `warnings.warn` messages are routed to logging as well. The 'syami'
    logger is set to `level`; other libraries keep their own level (WARNING by default), so their routine
    messages stay out. Returns the log file path. Calling it again replaces the previous handler.
    """
    logs_dir = logs_dir or resolve_paths().logs_dir
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / LOG_FILENAME

    close_logging()
    handler = RotatingFileHandler(
        log_path,
        maxBytes=MAX_LOG_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    handler._syami_handler = True  # type: ignore[attr-defined]
    logging.getLogger().addHandler(handler)
    logging.getLogger("syami").setLevel(level)
    logging.captureWarnings(True)

    return log_path


def close_logging() -> None:
    """Remove the handler configure_logging added (also one an older version put on the 'syami' logger)."""
    for logger in (logging.getLogger(), logging.getLogger("syami")):
        for handler in list(logger.handlers):
            if getattr(handler, "_syami_handler", False):
                logger.removeHandler(handler)
                handler.close()
    logging.captureWarnings(False)


def log_directory() -> Path | None:
    """The folder configure_logging writes to in this process, or None when logging is not configured."""
    for handler in logging.getLogger().handlers:
        if getattr(handler, "_syami_handler", False):
            return Path(getattr(handler, "baseFilename")).parent
    return None
