"""Named pause points for crash tests (Group 1, G1.0). Inert in normal use.

`barrier(name)` does nothing unless the environment variable `SYAMI_TEST_BARRIER_DIR` was set when this module
was first imported. Only test harnesses set it (tests/process_harness.py); Syami itself never does.

When it is set, `barrier(name)` for a name listed in `SYAMI_TEST_BARRIERS` (comma-separated; empty or unset
means every name):
1. writes `<dir>/<name>.<pid>.reached` (the process has arrived and is waiting);
2. waits until `<dir>/<name>.release` exists (then continues), or until the process is killed;
3. gives up after `SYAMI_TEST_BARRIER_TIMEOUT` seconds (default 300) and continues, so a forgotten test cannot
   hang a process forever; the timeout is recorded in `<name>.<pid>.timeout`.

With `SYAMI_TEST_BARRIER_SKIP=n`, the first n arrivals at each barrier are counted but do not wait, so a test can
stop a process at, say, the third document's admission.

A release file stays in place, so every later arrival at that barrier passes straight through. The arrival
count is kept in the `.reached` file, so a test can wait for the n-th arrival.

The names are fixed constants (`NAMES`); an unknown name is a programming error. Production code pays one
dictionary lookup per call while the variable is unset.
"""
from __future__ import annotations

import os
from pathlib import Path
import time

ENV_DIR = "SYAMI_TEST_BARRIER_DIR"
ENV_ONLY = "SYAMI_TEST_BARRIERS"
ENV_TIMEOUT = "SYAMI_TEST_BARRIER_TIMEOUT"
ENV_SKIP = "SYAMI_TEST_BARRIER_SKIP"

# Lifecycle boundaries of single-document publication (application/documents/worker.py, processing.py) and of
# index maintenance (infrastructure/vector/lancedb_store.py). Later groups add their own names here.
CLAIMED = "claimed"                  # a batch was claimed (status 'processing' committed), before any work
EXTRACTING = "extracting"            # in the isolated extraction child, a file is about to be read
AFTER_REHASH = "after_rehash"        # the re-hash matched the claim's hash; the file is about to be re-checked
PREPARED = "prepared"                # extracted, chunked and embedded; nothing written yet
JOURNAL_COMMITTED = "journal_committed"  # batched publication (G1.5): the batch's journal rows are committed
CHUNKS_APPENDED = "chunks_appended"  # the chunk rows are committed in LanceDB; the filename row is not
FILENAMES_APPENDED = "filenames_appended"  # batched: the filename rows are committed too; nothing admitted yet
WRITTEN = "written"                  # both LanceDB appends committed; SQLite still names the previous version
ADMITTED = "admitted"                # SQLite commit made the new version live; older rows not retired yet
RETIRED = "retired"                  # older versions deleted; the document is fully published
BEFORE_SWITCH = "before_switch"      # a rebuild was validated; the switch transaction has not started
BEFORE_OPTIMIZE = "before_optimize"  # maintain() is about to optimise a table
RECOVERING = "recovering"            # start-up recovery (G1.4) released orphaned claims; later steps not run yet
SCAN_COMMITTED = "scan_committed"    # a folder sweep committed a batch (its files and frontier marks, S6)

NAMES = frozenset({CLAIMED, EXTRACTING, AFTER_REHASH, PREPARED, JOURNAL_COMMITTED, CHUNKS_APPENDED,
                   FILENAMES_APPENDED, WRITTEN, ADMITTED, RETIRED, BEFORE_SWITCH, BEFORE_OPTIMIZE, RECOVERING,
                   SCAN_COMMITTED})

_DIR = os.environ.get(ENV_DIR) or None
_ONLY = frozenset(name.strip() for name in os.environ.get(ENV_ONLY, "").split(",") if name.strip())
try:
    _TIMEOUT = float(os.environ.get(ENV_TIMEOUT, "300"))
except ValueError:
    _TIMEOUT = 300.0
try:
    _SKIP = int(os.environ.get(ENV_SKIP, "0"))
except ValueError:
    _SKIP = 0
_POLL_SECONDS = 0.01


def enabled() -> bool:
    return _DIR is not None


def barrier(name: str) -> None:
    if _DIR is None:
        return
    if name not in NAMES:
        raise ValueError(f"unknown test barrier: {name!r}")
    if _ONLY and name not in _ONLY:
        return
    folder = Path(_DIR)
    pid = os.getpid()
    reached = folder / f"{name}.{pid}.reached"
    try:
        count = int(reached.read_text(encoding="ascii") or "0") + 1
    except (OSError, ValueError):
        count = 1
    # Written whole and renamed, so a test never reads a half-written count.
    temporary = folder / f"{name}.{pid}.reached.part"
    temporary.write_text(str(count), encoding="ascii")
    for attempt in range(100):
        try:
            os.replace(temporary, reached)
            break
        except PermissionError:
            # Windows refuses the replace while the test reads the file (S8: this surfaced as a "failed" document
            # in the crash tests). Retry briefly; the reader closes it at once.
            if attempt == 99:
                raise
            time.sleep(0.01)
    if count <= _SKIP:
        return
    release = folder / f"{name}.release"
    deadline = time.monotonic() + _TIMEOUT
    while not release.exists():
        if time.monotonic() >= deadline:
            (folder / f"{name}.{pid}.timeout").write_text(str(count), encoding="ascii")
            return
        time.sleep(_POLL_SECONDS)
