"""CODING_RULES §4.1 / D-023: default-level logs contain no file paths."""
import logging

from syami.application.indexing import index_directory
from syami.infrastructure.runtime.logging_setup import configure_logging


def test_info_level_indexing_logs_contain_no_paths(tmp_path, caplog):
    root = tmp_path / "private_folder_name"
    root.mkdir()
    (root / "secret_report.txt").write_text("content", encoding="utf-8")

    with caplog.at_level(logging.INFO, logger="syami"):
        index_directory(str(root), db_path=tmp_path / "s.db")
        (root / "secret_report.txt").unlink()
        index_directory(str(root), db_path=tmp_path / "s.db")

    messages = " ".join(record.getMessage() for record in caplog.records if record.levelno >= logging.INFO)
    assert "private_folder_name" not in messages
    assert "secret_report" not in messages


def test_configure_logging_writes_to_the_logs_directory(tmp_path):
    log_path = configure_logging(logs_dir=tmp_path / "logs")
    logging.getLogger("syami.test").info("hello from the test")
    for handler in logging.getLogger("syami").handlers:
        handler.flush()
    assert log_path.exists()
    assert "hello from the test" in log_path.read_text(encoding="utf-8")
