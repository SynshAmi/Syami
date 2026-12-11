"""Library warnings stay out of the conversation (D-122): with Syami's logging configured, a parser's warning in the
extraction child, a library logger's warning and a `warnings.warn` in the parent reach Syami's log file and nothing
reaches the console. Checked on a real process's stdout and stderr (file descriptors, not only Python's streams)."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap

SCRIPT = textwrap.dedent("""
    import logging, sys, warnings
    from pathlib import Path
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.infrastructure.documents.isolation import IsolatedExtractor

    if __name__ == "__main__":  # the extraction child is spawned: it imports this file without running it
        configure_logging(logs_dir=Path(sys.argv[1]))
        logging.getLogger("pypdf.parent_side").warning("a parent-side library warning")
        warnings.warn("a library user warning")
        logging.getLogger("syami.check").error("a genuine application error")
        extractor = IsolatedExtractor(timeout_seconds=120)
        try:
            extractor(1, sys.argv[2])
            print("READ")
        except Exception as error:
            print("NOT READ", type(error).__name__)
        extractor.close()
        print("DONE")
""")


def _run(tmp_path: Path, pdf: Path, logs: Path) -> subprocess.CompletedProcess:
    script = tmp_path / "quiet.py"
    script.write_text(SCRIPT, encoding="utf-8")
    environment = {**os.environ, "SYAMI_HOME": str(tmp_path / "home"), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(script), str(logs), str(pdf)], capture_output=True, text=True,
                          encoding="utf-8", timeout=300, env=environment)


def test_extraction_and_library_warnings_go_to_the_log_not_the_console(tmp_path):
    pdf = tmp_path / "damaged.pdf"
    pdf.write_bytes(b"%PDF-1.4 not really a pdf")  # pypdf logs "EOF marker not found", then fails
    logs = tmp_path / "logs"
    run = _run(tmp_path, pdf, logs)
    assert run.returncode == 0, run.stderr
    assert run.stderr == ""
    assert run.stdout.splitlines() == ["NOT READ PdfStreamError", "DONE"]  # read and refused by the child
    log = (logs / "syami.log").read_text(encoding="utf-8")
    assert "EOF marker not found" in log and "syami.extraction.child" in log  # relayed from the child
    assert "a parent-side library warning" in log
    assert "a library user warning" in log
    assert "a genuine application error" in log  # Syami's own errors are still recorded


def test_without_configured_logging_the_child_leaves_its_streams_alone(tmp_path):
    # Tools and tests: no log folder, so nothing is redirected and no extraction-output.log is written.
    from syami.infrastructure.documents.isolation import IsolatedExtractor

    pdf = tmp_path / "damaged.pdf"
    pdf.write_bytes(b"%PDF-1.4 not really a pdf")
    extractor = IsolatedExtractor(timeout_seconds=120)
    try:
        try:
            extractor(1, str(pdf))
        except Exception:
            pass
    finally:
        extractor.close()
    assert not list(tmp_path.rglob("extraction-output.log"))
