"""M1 spike 3: a minimal operation journal, executor and recovery, to test the proposed state
machine under crashes. Not product code; standard library only (plus the spike's ctypes shell
helpers when the real Recycle Bin is used).

Operation kinds:
- rename:     same-volume rename/move (one no-replace MoveFileExW)
- copy:       copy to '<dest>.syami-partial', fsync, verify SHA-256, publish by no-replace rename
- xmove:      cross-volume move of a file = copy (as above) -> recheck source fingerprint ->
              journal 'recycle_started' -> recycle the source -> journal the bin path
- xmove_dir:  the same for a folder: copy the tree into '<dest>.syami-partial\\', verify every
              file against the tree digest taken at planning, publish the folder with one
              no-replace rename, recycle the source folder

Recycle Bin: by default a stub that moves the source into a fake bin folder (round 1, one volume).
With SYAMI_SPIKE_RECYCLE=real the spike's IFileOperation + refusing-sink call is used (round 2,
test VHDX volumes only; spikes/m1/fsops/winshell.py).

Test hooks (round 2):
- SYAMI_SPIKE_KILL_AT names a step label; the process exits immediately (os._exit) there, as a
  power cut or kill would.
- HOOKS[label] = fn runs in-process at that label (fault injection: corrupt the partial file,
  create a colliding destination, change the source).
- GUARD(path) is called before every destructive step (delete, recycle, restore, publish); the
  round-2 harness sets it to the VHDX identity guard. Default: no check.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Callable

KILL_AT = os.environ.get("SYAMI_SPIKE_KILL_AT", "")
PARTIAL = ".syami-partial"
HOOKS: dict[str, Callable[[dict], object]] = {}
GUARD: Callable[[str], None] = lambda path: None  # noqa: E731


def real_recycle_mode() -> bool:
    return os.environ.get("SYAMI_SPIKE_RECYCLE", "") == "real"


def checkpoint(label: str, op: dict | None = None) -> None:
    hook = HOOKS.get(label)
    if hook is not None:
        hook(op or {})
    if KILL_AT == label:
        os._exit(137)


def sha(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_digest(folder: str) -> str:
    """Digest of a folder: sorted (relative path, size, SHA-256) of every file, plus empty folders."""
    lines = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames.sort()
        rel_dir = os.path.relpath(dirpath, folder)
        if not dirnames and not filenames:
            lines.append(f"D {rel_dir}")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            lines.append(f"F {os.path.normcase(os.path.join(rel_dir, name))} {os.path.getsize(full)} {sha(full)}")
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


def content_digest(path: str) -> str:
    return tree_digest(path) if os.path.isdir(path) else sha(path)


def fingerprint(path: str) -> tuple[int, int, int, int]:
    st = os.stat(path)
    size = 0 if os.path.isdir(path) else st.st_size
    return st.st_dev, st.st_ino, size, st.st_mtime_ns


SCHEMA = """
CREATE TABLE IF NOT EXISTS ops (
    id INTEGER PRIMARY KEY, task INTEGER, seq INTEGER, kind TEXT, src TEXT, dst TEXT,
    src_fp TEXT, src_hash TEXT, bin_path TEXT,
    state TEXT NOT NULL,   -- planned, started, copied, verified, recycle_started, source_removed, done,
                           -- not_done, skipped, failed, interrupted_both_exist, anomaly, undone
    detail TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS trace (op INTEGER, state TEXT, at REAL, detail TEXT);
"""


def connect(db: str) -> sqlite3.Connection:
    con = sqlite3.connect(db, isolation_level=None)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=FULL")  # a state change is durable before the filesystem step
    con.executescript(SCHEMA)
    return con


def set_state(con, op_id: int, state: str, **fields) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    now = time.time()
    con.execute(f"UPDATE ops SET state = ?, updated = ?{', ' + cols if cols else ''} WHERE id = ?",
                (state, now, *fields.values(), op_id))
    con.execute("INSERT INTO trace VALUES (?, ?, ?, ?)", (op_id, state, now, fields.get("detail")))


def plan(con, task: int, ops: list[tuple[str, str, str]]) -> list[int]:
    ids = []
    for seq, (kind, src, dst) in enumerate(ops):
        fp = ",".join(map(str, fingerprint(src)))
        src_hash = content_digest(src) if kind in ("copy", "xmove", "xmove_dir") else None
        cur = con.execute("INSERT INTO ops (task, seq, kind, src, dst, src_fp, src_hash, state, updated) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', ?)", (task, seq, kind, src, dst, fp, src_hash, time.time()))
        assert cur.lastrowid is not None
        ids.append(cur.lastrowid)
        con.execute("INSERT INTO trace VALUES (?, 'planned', ?, NULL)", (cur.lastrowid, time.time()))
    return ids


def _fp_matches(path: str, recorded: str) -> bool:
    try:
        return ",".join(map(str, fingerprint(path))) == recorded
    except FileNotFoundError:
        return False


def _remove_partial(partial: str) -> None:
    """Remove Syami's own temporary output (never anything under a final name)."""
    if not os.path.lexists(partial):
        return
    GUARD(partial)
    if os.path.isdir(partial):
        shutil.rmtree(partial)
    else:
        os.remove(partial)


def _copy_file(src: str, target: str, op: dict, first_block_hook: bool) -> None:
    with open(src, "rb") as i, open(target, "xb") as o:  # 'x': never overwrite, even our own name
        first = True
        for block in iter(lambda: i.read(1 << 20), b""):
            o.write(block)
            if first and first_block_hook:
                o.flush()
                checkpoint("mid_copy", op)
                first = False
        o.flush()
        os.fsync(o.fileno())
    shutil.copystat(src, target)


def _copy_verify_publish(con, op) -> bool:
    op_id, src, dst, src_hash = op["id"], op["src"], op["dst"], op["src_hash"]
    partial = dst + PARTIAL
    try:
        if op["kind"] == "xmove_dir":
            os.mkdir(partial)  # fails if it exists: never merge into anything
            first = True
            for dirpath, dirnames, filenames in os.walk(src):
                dirnames.sort()
                rel = os.path.relpath(dirpath, src)
                target_dir = partial if rel == "." else os.path.join(partial, rel)
                if rel != ".":
                    os.mkdir(target_dir)
                for name in sorted(filenames):
                    _copy_file(os.path.join(dirpath, name), os.path.join(target_dir, name), op, first)
                    first = False
        else:
            _copy_file(src, partial, op, True)
        checkpoint("after_copy", op)
        set_state(con, op_id, "copied")
        if content_digest(partial) != src_hash:
            _remove_partial(partial)
            set_state(con, op_id, "failed", detail="verification mismatch; copy removed, source untouched")
            return False
        set_state(con, op_id, "verified")
        checkpoint("after_verified", op)
        GUARD(dst)
        os.rename(partial, dst)  # no-replace publish (file or folder)
    except OSError as exc:
        _remove_partial(partial)
        reason = "destination appeared before publish" if isinstance(exc, FileExistsError) else f"OS error errno {exc.errno}"
        set_state(con, op_id, "failed", detail=f"{reason}: {type(exc).__name__} winerror {getattr(exc, 'winerror', None)}; copy removed, source untouched")
        return False
    checkpoint("after_publish", op)
    return True


def _recycle(path: str) -> str:
    GUARD(path)
    if real_recycle_mode():
        from spikes.m1.fsops import winshell
        result = winshell.recycle(path)
        if result.exists_after or not result.bin_item:
            raise OSError(f"recycle refused or failed (hr 0x{(result.performed_hr or 0):08x})")
        return result.bin_item
    return fake_recycle(path)


def execute(con, op_id: int) -> str:
    row = con.execute("SELECT * FROM ops WHERE id = ?", (op_id,)).fetchone()
    op = dict(zip([c[0] for c in con.execute("SELECT * FROM ops LIMIT 0").description], row))
    # Preconditions, rechecked immediately before acting
    if not _fp_matches(op["src"], op["src_fp"]):
        set_state(con, op_id, "skipped", detail="source changed or missing")
        return "skipped"
    if os.path.lexists(op["dst"]):
        set_state(con, op_id, "skipped", detail="destination exists")
        return "skipped"
    set_state(con, op_id, "started")
    checkpoint("after_started", op)
    try:
        if op["kind"] == "rename":
            GUARD(op["src"])
            os.rename(op["src"], op["dst"])
            checkpoint("after_rename", op)
        elif op["kind"] == "copy":
            if not _copy_verify_publish(con, op):
                return "failed"
        elif op["kind"] in ("xmove", "xmove_dir"):
            if not _copy_verify_publish(con, op):
                return "failed"
            if not _fp_matches(op["src"], op["src_fp"]) or content_digest(op["src"]) != op["src_hash"]:
                set_state(con, op_id, "interrupted_both_exist", detail="source changed after copy; not removed")
                return "interrupted_both_exist"
            set_state(con, op_id, "recycle_started")  # durable BEFORE the shell call (round-1 gap)
            checkpoint("after_recycle_started", op)
            bin_path = _recycle(op["src"])
            checkpoint("after_recycle", op)
            set_state(con, op_id, "source_removed", bin_path=bin_path)
            checkpoint("after_source_removed", op)
    except OSError as exc:
        set_state(con, op_id, "failed", detail=f"{type(exc).__name__}: winerror {getattr(exc, 'winerror', None)}: {exc}")
        return "failed"
    set_state(con, op_id, "done")
    return "done"


def fake_recycle(path: str) -> str:
    """Stand-in for the Recycle Bin (real behaviour: spikes/m1/fsops). Moves into a bin folder."""
    bin_dir = Path(os.environ["SYAMI_SPIKE_FAKE_BIN"])
    bin_dir.mkdir(exist_ok=True)
    target = str(bin_dir / f"$R{time.time_ns()}")
    os.rename(path, target)
    return target


def find_in_bin(src: str, src_hash: str | None, since: float) -> tuple[str | None, str]:
    """After a crash between the recycle call and journaling its result: locate the item.
    Real bin: a `$I` record naming the original path, deleted after `since`; fallback: a `$R` item
    whose content digest equals the planned one. Fake bin: content digest only."""
    if real_recycle_mode():
        from datetime import datetime, timezone
        from spikes.m1.fsops import winshell
        drive = os.path.splitdrive(src)[0]
        folder = winshell.bin_folder(drive)
        if os.path.isdir(folder):
            for entry in winshell.list_bin(drive):
                if (winshell.normalise(entry.original_path) == winshell.normalise(src)
                        and entry.deleted_at >= datetime.fromtimestamp(since - 2, timezone.utc)
                        and os.path.lexists(entry.data_path)):
                    return entry.data_path, "found by $I record"
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                if name.startswith("$R") and src_hash and content_digest(path) == src_hash:
                    return path, "found by content digest ($I record missing)"
        return None, "not found in the Recycle Bin"
    bin_dir = os.environ.get("SYAMI_SPIKE_FAKE_BIN", "")
    if bin_dir and os.path.isdir(bin_dir):
        for name in os.listdir(bin_dir):
            path = os.path.join(bin_dir, name)
            if src_hash and content_digest(path) == src_hash:
                return path, "found by content digest"
    return None, "not found in the bin"


def run_task(con, ids: list[int], stop_on_failure: bool = True) -> list[str]:
    outcomes = []
    for op_id in ids:
        outcome = execute(con, op_id)
        outcomes.append(outcome)
        if outcome == "failed" and stop_on_failure:
            break
    return outcomes


# --------------------------------------------------------------------------- recovery
def recover(con) -> list[tuple[int, str, str]]:
    """Resolve every operation left in an in-flight state, by inspecting the filesystem.
    Never continues a destructive step; returns (id, old state, new state)."""
    changes = []
    rows = con.execute("SELECT id, kind, src, dst, src_fp, src_hash, bin_path, state, updated FROM ops "
                       "WHERE state IN ('started', 'copied', 'verified', 'recycle_started', 'source_removed')").fetchall()
    for op_id, kind, src, dst, src_fp, src_hash, bin_path, state, updated in rows:
        _remove_partial(dst + PARTIAL)  # Syami's own temporary output, never visible under a final name
        src_here = _fp_matches(src, src_fp)
        fields: dict = {}
        if kind == "rename":
            dst_is_src = os.path.exists(dst) and fingerprint(dst)[:3] == tuple(map(int, src_fp.split(",")))[:3]
            new = "done" if (dst_is_src and not os.path.exists(src)) else "not_done" if (src_here and not os.path.exists(dst)) else "anomaly"
        else:
            dst_ok = os.path.exists(dst) and content_digest(dst) == src_hash
            if kind == "copy":
                new = "done" if dst_ok else "not_done"
            elif state == "source_removed":
                new = "done"
            elif dst_ok and src_here:
                new = "interrupted_both_exist"  # the user decides: finish (recycle source) or undo (recycle copy)
            elif not dst_ok and src_here:
                new = "not_done"
            elif dst_ok and not os.path.exists(src):
                found, how = find_in_bin(src, src_hash, updated)
                if found:
                    new, fields = "done", {"bin_path": found}
                    fields["detail"] = f"recovered from {state}; source {how}"
                else:
                    new, fields = "done", {"detail": f"recovered from {state}; source gone and {how}: undo impossible"}
            else:
                new = "anomaly"
        fields.setdefault("detail", f"recovered from {state}")
        set_state(con, op_id, new, **fields)
        changes.append((op_id, state, new))
    return changes


# --------------------------------------------------------------------------- undo
def _restore_from_bin(bin_path: str, original: str, expected_digest: str | None) -> str | None:
    """Validated restore of a real Recycle Bin item. Returns None on success, else a reason."""
    from spikes.m1.fsops import winshell
    folder, name = os.path.split(bin_path)
    info = os.path.join(folder, "$I" + name[2:])
    if not os.path.exists(bin_path):
        return "item no longer in the Recycle Bin"
    if not os.path.exists(info):
        return "Recycle Bin record ($I) missing; restore it from the Recycle Bin yourself"
    entry = winshell.parse_info_file(info)
    if winshell.normalise(entry.original_path) != winshell.normalise(original):
        return "Recycle Bin record names a different original path"
    if expected_digest and content_digest(bin_path) != expected_digest:
        return "Recycle Bin item differs from what was removed"
    GUARD(bin_path)
    GUARD(original)
    error = winshell.move_no_replace(bin_path, original)
    if error:
        return f"restore refused (Win32 error {error})"
    GUARD(info)
    os.remove(info)
    return None


def undo_task(con, task: int) -> list[tuple[int, str]]:
    """Inverse of each done operation, newest first, each with its own precondition."""
    out = []
    rows = con.execute("SELECT id, kind, src, dst, src_hash, bin_path FROM ops WHERE task = ? AND state = 'done' "
                       "ORDER BY seq DESC", (task,)).fetchall()
    for op_id, kind, src, dst, src_hash, bin_path in rows:
        if os.path.lexists(src):
            out.append((op_id, "skipped: original location occupied"))
            continue
        try:
            if kind == "rename":
                GUARD(dst)
                os.rename(dst, src)
            elif kind == "copy":
                if content_digest(dst) != src_hash:
                    out.append((op_id, "skipped: copy changed since")); continue
                _recycle(dst)
            elif kind in ("xmove", "xmove_dir"):
                if not os.path.exists(dst) or content_digest(dst) != src_hash:
                    out.append((op_id, "skipped: moved item changed or missing at the destination")); continue
                if real_recycle_mode():
                    if not bin_path:
                        out.append((op_id, "skipped: bin location unknown")); continue
                    reason = _restore_from_bin(bin_path, src, src_hash)
                    if reason:
                        out.append((op_id, f"skipped: {reason}")); continue
                else:
                    if not bin_path or not os.path.exists(bin_path):
                        out.append((op_id, "skipped: source no longer in the bin")); continue
                    os.rename(bin_path, src)
                _recycle(dst)  # the copy goes to the destination volume's Recycle Bin
        except OSError as exc:
            out.append((op_id, f"failed: winerror {getattr(exc, 'winerror', None)}")); continue
        set_state(con, op_id, "undone")
        out.append((op_id, "undone"))
    return out
