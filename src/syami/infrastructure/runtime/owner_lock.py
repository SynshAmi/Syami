"""One indexing owner per data folder (Group 1, G1.1).

`index.lock`, next to syami.db, is held by the one Syami process that may change the index: run the
background lane (scans, processing, upkeep, reconciliation, rebuilds, image encoding) and migrate the database
schema. Any other process on the same data folder is an **observer**: it searches, shows status, runs file tasks
(one at a time in all windows, under `tasks.lock`) and records folder and workspace changes in SQLite, but never writes to LanceDB
or changes the schema.

The lock is an OS byte-range lock (`msvcrt.locking`, non-blocking) on a handle the process keeps open, so the
operating system releases it when the process ends, however it ends. Python opens files non-inheritable, so a
child process (the isolated extractor, llama-server) never holds it.

**Lock order:** `index.lock` before `tasks.lock`, never the reverse. Both are only ever tried without waiting, so
two processes cannot deadlock on them.

Inside one process, `IndexOwnership` (one per data folder) records which holder (a session) owns the index, so a
second session object in the same process is an observer too. A schema migration needs the lock: taken briefly by
a process that does not own the index, or used directly by the owner (`migration_guard`).
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import threading
from typing import Any

logger = logging.getLogger(__name__)

LOCK_FILENAME = "index.lock"


class SchemaUpgradeBlocked(RuntimeError):
    """The database needs a schema upgrade, and another Syami process owns the index."""

    def __init__(self, db_path: Path):
        super().__init__(
            "Your Syami data needs an update, but another Syami window is using it (probably an older version). "
            "Close the other Syami windows, then start Syami again. Nothing was changed.")
        self.db_path = db_path


class MigrationBackupRefused(SchemaUpgradeBlocked):
    """The schema upgrade waits: its pre-upgrade backup copy did not fit in free space above the reserve."""

    def __init__(self, db_path: Path, detail: str):
        RuntimeError.__init__(
            self, "Your Syami data needs an update, and Syami first keeps a backup copy of it, but there is not "
            f"enough free space for the copy ({detail}). Free some space, then start Syami again. Nothing was changed.")
        self.db_path = db_path


class FileLock:
    """An exclusive, non-blocking lock on byte 0 of a file, held while this object keeps its handle."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._handle: Any = None

    @property
    def held(self) -> bool:
        return self._handle is not None

    def acquire(self) -> bool:
        if self._handle is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")  # noqa: SIM115 - kept open while the lock is held
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self._handle.close()
        self._handle = None


class IndexOwnership:
    """The index lock of one data folder, as seen by this process."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._file = FileLock(self.db_path.parent / LOCK_FILENAME)
        self._holder: object | None = None
        self._lock = threading.RLock()

    def try_acquire(self, holder: object) -> bool:
        """Become the owner without waiting. True if `holder` owns the index now."""
        with self._lock:
            if self._holder is not None:
                return self._holder is holder
            if not self._file.acquire():
                return False
            self._holder = holder
            # No path: the data folder is %LOCALAPPDATA%\Syami by default, which holds the user name (D-023, D-125).
            logger.info("This Syami process (%d) is the indexing owner of its data folder.", os.getpid())
            return True

    def owned_by(self, holder: object) -> bool:
        with self._lock:
            return self._holder is not None and self._holder is holder

    @property
    def owned_here(self) -> bool:
        """True if some holder in this process owns the index."""
        with self._lock:
            return self._holder is not None

    def release(self, holder: object) -> None:
        with self._lock:
            if self._holder is None or self._holder is not holder:
                return
            self._holder = None
            self._file.release()

    @contextmanager
    def migration_guard(self) -> Iterator[None]:
        """Run a schema migration: with the lock this process already owns, or with the lock taken for the
        migration only. Raises SchemaUpgradeBlocked if another process owns the index."""
        with self._lock:
            if self._holder is not None:
                yield
                return
            if not self._file.acquire():
                raise SchemaUpgradeBlocked(self.db_path)
            try:
                yield
            finally:
                self._file.release()


_OWNERSHIP: dict[str, IndexOwnership] = {}
_OWNERSHIP_LOCK = threading.Lock()


def ownership_for(db_path: Path | str) -> IndexOwnership:
    """The one IndexOwnership object of this process for a data folder."""
    key = os.path.normcase(str(Path(db_path).resolve()))
    with _OWNERSHIP_LOCK:
        ownership = _OWNERSHIP.get(key)
        if ownership is None:
            ownership = _OWNERSHIP[key] = IndexOwnership(Path(db_path).resolve())
        return ownership
