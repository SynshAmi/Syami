"""The process the crash-test harness starts and kills (tests/process_harness.py). Not a test module.

Usage: python tests/process_child.py <SYAMI_HOME> <mode> [folder]

Modes:
- `setup <folder>`: create the data folder and the active index, and add <folder> as an indexed folder. Exits.
- `cycle`: one indexing cycle through the background lane's own path: `DocumentProcessingScheduler.run_cycle`
  with a checkpoint (scan each folder, index maintenance, process batch by batch with the interim upkeep,
  reconcile). Extraction runs in the scheduler's isolated extraction child process, as in the product.
  This is the raw scheduler, without a session: it takes no index lock (tools and tests only). It prints an
  `append` event (document ids, time) after each LanceDB append. `no-file-id`: the drive gives no file identity.
- `exclude <path>`: another window's `/exclusions add <path>`. Prints a `saved` event once the rule is committed.
- `request <text> <word> <file>`: a one-shot request, as typed. Prints a `read` event before each file is hashed, and
  waits before the first one whose name holds <word> until <file> exists. The result: the text shown, and the files listed.
- `session <retry seconds> <run seconds> [search]`: an interactive session (SessionCoordinator, background
  lane, index ownership, G1.1) for <run seconds> (0: until killed). Prints a JSON event line when it starts
  (`started`: pid, owner, the start-up recovery report of G1.4), when it becomes the owner (`owner`, with its
  recovery report) and after each lane cycle (`cycle`). With `search`,
  a thread searches every 0.2 s and the final line counts the searches and their errors.
- `search <query>`: the one-shot `syami search` path (SessionCoordinator(background=False)), printing the result
  count; a blocked schema upgrade prints its message and exits 1, as the CLI does.
- `search_loop <seconds>`: the one-shot search path (as `search`) repeated for <seconds>, with word, quoted-phrase
  and meaning queries; prints `ready` once the first search finished, and finally the counts of searches, errors
  and degraded responses (G1.2: a reader beside an owner's maintenance).
- `hold_lock`: take the data folder's index lock (owner_lock.FileLock) without waiting, print whether it was
  taken, and hold it until killed.

What differs from the product, and why:
- the embedder is the tests' deterministic bag-of-words embedder (no model download or load; the vectors have the
  real dimension and model id, so the index is the real schema);
- nothing else is replaced: SQLite, LanceDB, the worker, the processing service, upkeep and reconciliation are the
  real ones.

The last line on stdout is a JSON object: {"mode", "pid", "result"}. Barriers come from the environment
(syami.infrastructure.runtime.test_barrier), set by the harness.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "src", ROOT, ROOT / "eval"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))


def _plain(value):
    return json.loads(json.dumps(value, default=lambda o: getattr(o, "__dict__", str(o))))


def _event(name: str, **fields) -> None:
    import time

    print(json.dumps({"event": name, "t": time.time(), "pid": os.getpid(), **fields}, default=str), flush=True)


def _report_appends() -> None:
    import time

    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    append = LanceDBVectorStore._append

    def reported(self, table_name, rows, *args, **kwargs):
        append(self, table_name, rows, *args, **kwargs)
        done = time.time()
        _event("append", table=table_name, ids=sorted(set(rows.column("document_id").to_pylist())), done=done)
    LanceDBVectorStore._append = reported  # type: ignore[method-assign]


def _request(db: Path, text: str, word: str, release: str) -> dict:
    import io
    import time

    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.filesystem import operations as fsops
    from syami.interface.console import make_console
    from syami.interface.render import render
    from tests.search_env import BagOfWordsEmbedder

    window = SessionCoordinator(db, background=False, embedder=BagOfWordsEmbedder(), vision=None)
    window.start()
    read, hold = fsops.sha256_file, [True]

    def reading(path):
        _event("read", file=os.path.basename(path))
        if hold[0] and word in os.path.basename(path):
            hold[0] = False
            deadline = time.monotonic() + 60
            while not os.path.exists(release) and time.monotonic() < deadline:
                time.sleep(0.02)
        return read(path)
    fsops.sha256_file = reading
    outcome = window.handle(window.route(text))
    shown = io.StringIO()
    render(make_console(file=shown, width=400), outcome)
    sets = window._sets()
    window.shutdown()
    return {"shown": shown.getvalue(), "listed": sorted({r.document.filename for s in sets for r in s.items})}


def _session(db: Path, retry: float, run_seconds: float, search: bool) -> dict:
    import threading
    import time

    from syami.application.session.coordinator import SessionCoordinator
    from tests.search_env import BagOfWordsEmbedder

    coordinator = SessionCoordinator(db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                                     owner_retry_seconds=retry)
    coordinator.start()
    owner = coordinator.is_index_owner
    _event("started", owner=owner, observing=coordinator.observing, recovery=_plain(coordinator.recovery_report))
    searches = {"count": 0, "errors": [], "degraded": 0}
    stop = threading.Event()

    def searching():
        number = 0
        while not stop.is_set():
            try:
                outcome = coordinator.search(f"uniqueword{number % 50:04}")
                searches["degraded"] += bool(outcome.result_set.response.degraded)
            except Exception as error:  # counted, never hidden
                searches["errors"].append(f"{type(error).__name__}: {error}"[:200])
            searches["count"] += 1
            number += 1
            stop.wait(0.2)

    reader = threading.Thread(target=searching, daemon=True)
    if search:
        reader.start()
    cycles = 0
    deadline = time.monotonic() + run_seconds if run_seconds > 0 else float("inf")
    while time.monotonic() < deadline:
        if coordinator.is_index_owner and not owner:
            owner = True
            _event("owner", recovery=_plain(coordinator.recovery_report))
        lane = coordinator.lane
        snapshot = lane.snapshot() if lane is not None else None
        if snapshot is not None and snapshot.cycles > cycles:
            cycles = snapshot.cycles
            _event("cycle", cycles=cycles, result=_plain(snapshot.last_result))
        time.sleep(0.05)
    stop.set()
    if search:
        reader.join(10)
    coordinator.shutdown()
    return {"owner": owner, "cycles": cycles, "searches": searches["count"], "search_errors": searches["errors"],
            "degraded_searches": searches["degraded"]}


def main(argv: list[str]) -> int:
    home, mode = Path(argv[0]), argv[1]
    os.environ["SYAMI_HOME"] = str(home)
    db = home / "syami.db"
    if mode == "setup":
        from syami.application.folders import add_folder
        from syami.application.index_registry import ensure_registry

        home.mkdir(parents=True, exist_ok=True)
        ensure_registry(db)
        add_folder(db, argv[2])
        result = {"folder": argv[2]}
    elif mode == "cycle":
        from syami.application.documents.scheduler import DocumentProcessingScheduler
        from tests.search_env import BagOfWordsEmbedder

        _report_appends()
        if "no-file-id" in argv[2:]:  # as on some network and FAT drives
            from syami.infrastructure.filesystem import scanner

            scanner.file_identity = lambda stat_result: None
        scheduler = DocumentProcessingScheduler(embedder=BagOfWordsEmbedder(), db_path=db)
        result = _plain(scheduler.run_cycle(lambda stage: True))
    elif mode == "exclude":
        from syami.application.session.coordinator import SessionCoordinator
        from tests.search_env import BagOfWordsEmbedder

        window = SessionCoordinator(db, background=False, embedder=BagOfWordsEmbedder(), vision=None)
        window.start()
        _event("asking")
        outcome = window.handle(window.route(f"/exclusions add {argv[2]}"))
        _event("saved")
        result = type(outcome).__name__
    elif mode == "request":
        result = _request(db, *argv[2:5])
    elif mode == "session":
        result = _session(db, float(argv[2]), float(argv[3]), len(argv) > 4 and argv[4] == "search")
    elif mode == "search":
        from syami.application.session.coordinator import SessionCoordinator
        from syami.infrastructure.runtime.owner_lock import SchemaUpgradeBlocked
        from tests.search_env import BagOfWordsEmbedder

        coordinator = SessionCoordinator(db, background=False, embedder=BagOfWordsEmbedder(), vision=None)
        try:
            coordinator.start()
            outcome = coordinator.search(argv[2])
        except SchemaUpgradeBlocked as error:
            print(str(error), flush=True)
            return 1
        result = {"results": len(outcome.result_set.response.results)}
    elif mode == "search_loop":
        import time

        from syami.application.session.coordinator import SessionCoordinator
        from tests.search_env import BagOfWordsEmbedder

        coordinator = SessionCoordinator(db, background=False, embedder=BagOfWordsEmbedder(), vision=None)
        coordinator.start()
        queries = ["uniqueword0001", '"uniqueword0002"', "kalman filter budget", "notes about orbit"]
        counts = {"searches": 0, "errors": [], "degraded": 0, "results": 0}
        deadline = time.monotonic() + float(argv[2])
        while time.monotonic() < deadline:
            try:
                response = coordinator.search(queries[counts["searches"] % len(queries)]).result_set.response
                counts["degraded"] += bool(response.degraded)
                counts["results"] += len(response.results)
            except Exception as error:  # counted, never hidden
                counts["errors"].append(f"{type(error).__name__}: {error}"[:300])
            counts["searches"] += 1
            if counts["searches"] == 1:
                _event("ready")
        result = counts
    elif mode == "hold_lock":
        import time

        from syami.infrastructure.runtime.owner_lock import LOCK_FILENAME, FileLock

        lock = FileLock(home / LOCK_FILENAME)
        _event("held", ok=lock.acquire())
        while True:
            time.sleep(1)
    else:
        print(f"unknown mode {mode!r}", file=sys.stderr)
        return 2
    print(json.dumps({"mode": mode, "pid": os.getpid(), "result": result}), flush=True)
    return 0


if __name__ == "__main__":
    # The isolated extractor uses multiprocessing (spawn on Windows); its child re-imports this file as
    # __mp_main__, so the work must stay behind this guard.
    sys.exit(main(sys.argv[1:]))
