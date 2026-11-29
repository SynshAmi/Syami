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
    """Configure the 'syami' logger with a size-capped rotating log file.

    Returns the log file path. Calling it again replaces the previous handler.
    """
    logs_dir = logs_dir or resolve_paths().logs_dir
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / LOG_FILENAME

    logger = logging.getLogger("syami")
    for handler in list(logger.handlers):
        if getattr(handler, "_syami_handler", False):
            logger.removeHandler(handler)
            handler.close()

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
    logger.addHandler(handler)
    logger.setLevel(level)

    return log_path
