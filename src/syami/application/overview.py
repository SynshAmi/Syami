"""What a workspace holds, for an interface that shows it at a glance: its files grouped by kind, and the complete
list behind each group.

Read-only, from SQLite (the authority for metadata, D-016), through the workspace's own predicate, so a file an
exclusion leaves out is never counted or listed. Groups are views: no file is moved or changed. Every live file is
in exactly one group, so the groups add up to the workspace's total.
"""
from __future__ import annotations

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
    from syami.application.status import category_of

    connection = get_connection(db_path)
    try:
        inside = [workspace_predicate(connection, workspace) for workspace in workspaces]
        if not inside:
            return 0
        rows = connection.execute(
            "SELECT processing_status AS status, content_state AS state, COUNT(*) AS n FROM documents WHERE deleted_at IS NULL "
            f"AND ({' OR '.join(f'({p.sql})' for p in inside)}) GROUP BY processing_status, content_state",
            [value for p in inside for value in p.params]).fetchall()
    finally:
        connection.close()
    return sum(row["n"] for row in rows if category_of(row["status"], row["state"]) not in ("waiting", "failed"))
