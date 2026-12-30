"""What a workspace holds, for an interface that shows it at a glance: its files grouped by kind, and the complete
list behind each group.

Read-only, from SQLite (the authority for metadata, D-016), through the workspace's own predicate, so a file an
exclusion leaves out is never counted or listed. Groups are views: no file is moved or changed. Every live file is
in exactly one group, so the groups add up to the workspace's total.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import os

from syami.application.search.planning import vocabulary as types
from syami.application.workspaces import Workspace, workspace_predicate
from syami.domain.document import FORMAT_FAMILIES
from syami.infrastructure.database.db import get_connection

_MEDIA = frozenset({".mp3", ".wav", ".flac", ".m4a", ".mp4", ".mov", ".avi", ".mkv", ".webm"})
# Readable as plain text, but prose or records rather than code
_TEXT = frozenset({*types.TEXT, ".log", ".rst", ".org", ".tex", ".bib", ".rtf", ".srt", ".vtt", ".odt", ".ott"})
_MARKDOWN = frozenset({*types.MARKDOWN, ".markdown", ".mdx", ".rmd", ".qmd"})


def _read_as(*families: str) -> frozenset[str]:
    return frozenset(extension for extension, family in FORMAT_FAMILIES.items() if family in families)


# (key, title, extensions); a file belongs to the first group that names its extension, else to "other"
GROUPS: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("pdf", "PDFs", frozenset(types.PDF)),
    ("word", "Word", frozenset(types.WORD) | _read_as("docx")),
    ("slides", "Presentations", frozenset(types.PRESENTATION) | _read_as("pptx") | {".odp", ".otp"}),
    ("spreadsheet", "Spreadsheets", frozenset(types.SPREADSHEET) | _read_as("xlsx", "xls", "csv") | {".ods", ".ots"}),
    ("markdown", "Markdown", _MARKDOWN),
    ("text", "Text", _TEXT),
    ("image", "Images", frozenset(types.IMAGE) | _read_as("image")),
    ("code", "Code", _read_as("text", "html", "notebook")),
    ("media", "Audio and video", _MEDIA),
)
OTHER = ("other", "Other")


@dataclass(frozen=True)
class TypeGroup:
    key: str
    title: str
    files: int


def group_of(extension: str | None) -> str:
    wanted = (extension or "").lower()
    return next((key for key, _, extensions in GROUPS if wanted in extensions), OTHER[0])


def group_title(key: str) -> str | None:
    return next((title for name, title, _ in (*GROUPS, (*OTHER, frozenset())) if name == key), None)


def type_groups(db_path, workspace: Workspace) -> tuple[TypeGroup, ...]:
    """The groups that have files, largest first."""
    counts: dict[str, int] = {}
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        for row in connection.execute("SELECT extension, COUNT(*) AS n FROM documents WHERE deleted_at IS NULL "
                                      f"AND ({predicate.sql}) GROUP BY extension", predicate.params):
            key = group_of(row["extension"])
            counts[key] = counts.get(key, 0) + row["n"]
    finally:
        connection.close()
    return tuple(TypeGroup(key, group_title(key) or key, n) for key, n in
                 sorted(counts.items(), key=lambda item: (item[0] == OTHER[0], -item[1], item[0])))


def extensions(db_path, workspace: Workspace) -> tuple[str, ...]:
    """Every file ending in this workspace, "" for files without one."""
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        return tuple(sorted({(row["extension"] or "").lower() for row in connection.execute(
            f"SELECT DISTINCT extension FROM documents WHERE deleted_at IS NULL AND ({predicate.sql})", predicate.params)}))
    finally:
        connection.close()


def files_in_group(db_path, workspace: Workspace, key: str) -> tuple[int, ...]:
    """The ids of every live file of the group in this workspace, by name."""
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        rows = connection.execute("SELECT id, extension FROM documents WHERE deleted_at IS NULL "
                                  f"AND ({predicate.sql}) ORDER BY filename COLLATE NOCASE, path", predicate.params)
        return tuple(row["id"] for row in rows if group_of(row["extension"]) == key)
    finally:
        connection.close()


def files_in_folder(db_path, workspace: Workspace, folder: str) -> tuple[int, ...]:
    """The ids of every live file under one folder of this workspace, by name."""
    inside = os.path.normcase(folder).rstrip("\\/") + "\\"
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        rows = connection.execute("SELECT id, path FROM documents WHERE deleted_at IS NULL "
                                  f"AND ({predicate.sql}) ORDER BY filename COLLATE NOCASE, path", predicate.params)
        return tuple(row["id"] for row in rows if os.path.normcase(row["path"]).startswith(inside))
    finally:
        connection.close()


@dataclass(frozen=True)
class FileRef:
    """One file as it was when the user pointed at it: its document, path and Windows identity."""
    document_id: int
    path: str
    file_id: str | None


def shared_mark(db_path) -> str:
    """Changes whenever any Syami window changes the workspaces, their folders, the exclusions or the task history, so
    an open interface knows when to read them again. Holds counts, ids and times only."""
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            "SELECT (SELECT GROUP_CONCAT(id || ':' || created_at || ':' || name) FROM workspaces), "
            "(SELECT COUNT(*) || ':' || COALESCE(MAX(added_at), 0) FROM workspace_roots), "
            "(SELECT value FROM meta WHERE key = 'exclusion_generation'), "
            "(SELECT COUNT(*) || ':' || COALESCE(MAX(id), 0) || ':' || COALESCE(MAX(finished_at), 0) FROM tasks)"
        ).fetchone()
        return hashlib.sha256(repr(tuple(row)).encode()).hexdigest()[:16]
    finally:
        connection.close()


def files_unread(db_path, workspace: Workspace) -> tuple[int, ...]:
    """The ids of every live file whose reading failed, by name: found by name only, nothing inside them is indexed."""
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        return tuple(row["id"] for row in connection.execute(
            "SELECT id FROM documents WHERE deleted_at IS NULL AND processing_status = 'failed' "
            f"AND ({predicate.sql}) ORDER BY filename COLLATE NOCASE, path", predicate.params))
    finally:
        connection.close()


def skipped_files(db_path, workspace: Workspace) -> tuple[int, ...]:
    """The files the user chose not to wait for: found by name only until they are read after all."""
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        return tuple(row["id"] for row in connection.execute(
            "SELECT id FROM documents WHERE deleted_at IS NULL AND content_state_reason = 'skipped' "
            f"AND processing_status <> 'pending' AND ({predicate.sql})", predicate.params))
    finally:
        connection.close()


def read_again(db_path, document_ids) -> int:
    """Queue skipped files once more."""
    connection = get_connection(db_path)
    try:
        for document_id in document_ids:
            connection.execute("UPDATE documents SET processing_status = 'pending', attempt_count = 0, next_attempt_at = NULL "
                               "WHERE id = ? AND deleted_at IS NULL AND content_state_reason = 'skipped'", (document_id,))
        connection.commit()
        return len(document_ids)
    finally:
        connection.close()


@dataclass(frozen=True)
class LargeFolder:
    path: str
    files: int
    mostly: str  # what most of its files are, as its group's title says it
    program: bool


LARGE_FOLDER_FILES = 150
LARGE_FOLDER_SHARE = 0.06  # of the workspace's files
def places_for_files(db_path, workspace: Workspace, folders: Sequence[str]) -> list[str]:
    """Those of `folders` that people keep files in, for "move to": the workspace's folders and the ones right inside them.
    Left out: programs, and folders where most files are of a kind only a program opens, such as a plugin's presets
    (the owner's Documents offered 68 folders of two music programs, 2026-12-30)."""
    from syami.application.programs import Programs

    roots = [os.path.normcase(os.path.normpath(root.path)) for root in workspace.roots]
    held: dict[str, list[int]] = {}  # folder -> its files, and how many of them only a program opens
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        for row in connection.execute(f"SELECT path, extension FROM documents WHERE deleted_at IS NULL AND ({predicate.sql})", predicate.params):
            path, strange = os.path.normcase(row["path"]), group_of(row["extension"]) == OTHER[0]
            for root in roots:
                if path.startswith(root.rstrip(os.sep) + os.sep):
                    parts = path[len(root.rstrip(os.sep)) + 1:].split(os.sep)[:-1]
                    for deep in (1, 2):
                        if len(parts) >= deep:
                            count = held.setdefault(os.path.join(root, *parts[:deep]), [0, 0])
                            count[0] += 1
                            count[1] += strange
    finally:
        connection.close()
    programs, good, out = Programs(root.path for root in workspace.roots), set(roots), []
    for folder in folders:  # those nearest to the top first
        key = os.path.normcase(os.path.normpath(folder))
        if os.path.dirname(key) not in good or programs.folder_of(os.path.join(folder, "x")) is not None:
            continue
        files, strange = held.get(key, (0, 0))
        if strange * 2 < files if files else _free_for_files(folder):
            out.append(folder)
            if os.path.dirname(key) in roots:
                good.add(key)
    return out


def _free_for_files(folder: str) -> bool:
    """Whether a folder without known files is empty, or has files of a usual kind that were not looked at yet."""
    try:
        with os.scandir(folder) as entries:
            found = [entry.is_file() and group_of(os.path.splitext(entry.name)[1]) != OTHER[0] for entry in entries if entry.name.lower() != "desktop.ini"]
    except OSError:
        return False
    return not found or any(found)


MOST_LARGE_FOLDERS = 5
NEARLY_ALL = 0.5  # a folder with more of the files than this is what the workspace is for: only the heavy parts inside it are named


def large_folders(db_path, workspace: Workspace) -> tuple[LargeFolder, ...]:
    """Folders inside the workspace that hold unusually many of its files, a program's first: worth a look before Syami
    reads them all. Folders of documents are what people want read, so they are never pointed out."""
    from syami.application.programs import Programs

    roots = [os.path.normpath(root.path) for root in workspace.roots]
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        rows = connection.execute("SELECT COALESCE(display_path, path) AS path, extension FROM documents WHERE deleted_at IS NULL "
                                  f"AND ({predicate.sql})", predicate.params).fetchall()
    finally:
        connection.close()
    held: dict[str, dict[str, int]] = {}
    names: dict[str, str] = {}
    tops = {os.path.normcase(root) for root in roots}
    for row in rows:
        group, folder = group_of(row["extension"]), os.path.dirname(row["path"])
        while (key := os.path.normcase(folder)) not in tops and os.path.dirname(folder) != folder:
            names.setdefault(key, folder)
            counts = held.setdefault(key, {})
            counts[group] = counts.get(group, 0) + 1
            folder = os.path.dirname(folder)
    least = max(LARGE_FOLDER_FILES, LARGE_FOLDER_SHARE * len(rows))
    large = {key: sum(counts.values()) for key, counts in held.items() if sum(counts.values()) >= least}
    programs, found = Programs(roots), []
    for key in sorted(large, key=len):  # outer folders first
        if any(key.startswith(os.path.normcase(taken.path) + os.sep) for taken in found):
            continue
        program = programs.is_program(names[key])
        inner = [k for k in large if k.startswith(key + os.sep)]
        if inner and large[key] > NEARLY_ALL * len(rows):
            continue
        if not program and inner and max(large[k] for k in inner) >= 0.6 * large[key]:
            continue  # nearly all of it is in one folder further in: that one is the one to look at
        most, count = max(held[key].items(), key=lambda item: item[1])
        if not program and (most in ("pdf", "word", "slides", "spreadsheet", "markdown") or count < 0.4 * large[key]):
            continue
        found.append(LargeFolder(names[key], large[key], group_title(most) or most, program))
    return tuple(sorted(found, key=lambda f: (not f.program, -f.files))[:MOST_LARGE_FOLDERS])


def still_listed(db_path, document_ids) -> list[int]:
    """Those of these files that are still in the index, in the same order."""
    wanted = [int(i) for i in document_ids]
    connection = get_connection(db_path)
    try:
        have = {row["id"] for start in range(0, len(wanted), 500) for row in connection.execute(
            f"SELECT id FROM documents WHERE deleted_at IS NULL AND id IN ({','.join(map(str, wanted[start:start + 500]))})")}
    finally:
        connection.close()
    return [i for i in wanted if i in have]


def reading_states(db_path, document_ids) -> dict[int, str]:
    """How far Syami got with each of these files: the same categories as `/status` (status.COVERAGE_KEYS)."""
    from syami.application.status import category_of

    wanted, found = tuple(dict.fromkeys(document_ids)), {}
    connection = get_connection(db_path)
    try:
        for start in range(0, len(wanted), 500):
            part = wanted[start:start + 500]
            for row in connection.execute("SELECT id, processing_status, content_state FROM documents WHERE id IN "
                                          f"({','.join('?' * len(part))})", part):
                found[row["id"]] = category_of(row["processing_status"], row["content_state"])
    finally:
        connection.close()
    return found


def readable_files(db_path, workspace: Workspace) -> dict[int, int]:
    """The workspace's files Syami has read, each with the version of its text in the index."""
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        return dict(map(tuple, connection.execute(
            "SELECT id, indexed_chunk_version FROM documents WHERE deleted_at IS NULL AND content_state = 'content_indexed' AND "
            f"indexed_chunk_version IS NOT NULL AND ({predicate.sql})", predicate.params)))
    finally:
        connection.close()


def content_state(db_path, workspace: Workspace) -> tuple[int, int, int]:
    """Changes whenever a readable file of the workspace is added, removed, left out or read again."""
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        row = connection.execute("SELECT COUNT(*) AS n, COALESCE(SUM(id), 0) AS ids, COALESCE(SUM(id * "
                                 "COALESCE(indexed_chunk_version, 0) % 1000003), 0) AS versions FROM documents WHERE "
                                 f"deleted_at IS NULL AND content_state = 'content_indexed' AND ({predicate.sql})",
                                 predicate.params).fetchone()
        return workspace.id, row["n"], row["ids"] * 1_000_003 + row["versions"]
    finally:
        connection.close()


def file_refs(db_path, document_ids, workspace: Workspace | None = None) -> dict[int, FileRef]:
    """The live files among these ids, as they are now; with `workspace`, only the ones it includes."""
    wanted = tuple(dict.fromkeys(document_ids))
    found: dict[int, FileRef] = {}
    connection = get_connection(db_path)
    try:
        within, params = "1", ()
        if workspace is not None:
            predicate = workspace_predicate(connection, workspace)
            within, params = predicate.sql, tuple(predicate.params)
        for start in range(0, len(wanted), 500):
            part = wanted[start:start + 500]
            for row in connection.execute("SELECT id, path, display_path, file_id FROM documents WHERE deleted_at IS "
                                          f"NULL AND id IN ({','.join('?' * len(part))}) AND ({within})",
                                          (*part, *params)):
                found[row["id"]] = FileRef(row["id"], row["display_path"] or row["path"], row["file_id"])
    finally:
        connection.close()
    return found


def ready_files(db_path, workspaces) -> int:
    """How many files searches can find now, in all these workspaces together: not those still to be read, nor those that
    could not be read. A file in two of them counts once."""
    return totals(db_path, workspaces)["ready"]


def totals(db_path, workspaces) -> dict[str, int]:
    """The files of all these workspaces together, each once: how many, their size on the disk, and how many searches can find."""
    from syami.application.status import category_of

    connection = get_connection(db_path)
    try:
        inside = [workspace_predicate(connection, workspace) for workspace in workspaces]
        rows = connection.execute(
            "SELECT processing_status AS status, content_state AS state, COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes FROM documents WHERE deleted_at IS NULL "
            f"AND ({' OR '.join(f'({p.sql})' for p in inside)}) GROUP BY processing_status, content_state",
            [value for p in inside for value in p.params]).fetchall() if inside else []
    finally:
        connection.close()
    return {"files": sum(row["n"] for row in rows), "bytes": sum(row["bytes"] for row in rows),
            "ready": sum(row["n"] for row in rows if category_of(row["status"], row["state"]) not in ("waiting", "failed"))}
