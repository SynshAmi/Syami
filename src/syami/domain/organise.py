"""Organising workflows (M6, D-079): pure rules for sorting into folders and batch renaming.

No I/O. Planning (application/tasks/planning.py) turns these into the four primitive operations
(create folder, move), so every workflow gets the same preview, approval, journal and undo.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os

SORT_KEYS = ("type", "extension", "year", "month", "size")

_TYPES: dict[str, tuple[str, ...]] = {
    "Documents": (".pdf", ".doc", ".docx", ".docm", ".odt", ".rtf", ".txt", ".md", ".tex", ".epub"),
    "Spreadsheets": (".xls", ".xlsx", ".xlsm", ".ods", ".csv", ".tsv"),
    "Presentations": (".ppt", ".pptx", ".pptm", ".ppsx", ".odp", ".key"),
    "Images": (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".heif", ".svg",
               ".ico", ".raw", ".cr2", ".nef", ".arw", ".dng"),
    "Videos": (".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm", ".m4v", ".flv", ".3gp"),
    "Audio": (".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".wma", ".opus"),
    "Archives": (".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"),
    "Code": (".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".rb", ".php", ".html",
             ".css", ".json", ".xml", ".yaml", ".yml", ".sql", ".sh", ".ps1", ".ipynb"),
    "Programs": (".exe", ".msi", ".msix", ".appx", ".bat", ".cmd", ".apk"),
}
_TYPE_OF = {ext: name for name, exts in _TYPES.items() for ext in exts}
MB = 1024 * 1024


def sort_folder(key: str, filename: str, size: int, modified_at: float) -> str:
    """The subfolder a file goes into when sorting by `key` (one of SORT_KEYS)."""
    extension = os.path.splitext(filename)[1].lower()
    if key == "type":
        return _TYPE_OF.get(extension, "Other")
    if key == "extension":
        return extension[1:].upper() if extension else "No extension"
    if key in ("year", "month"):
        stamp = datetime.fromtimestamp(modified_at)
        return f"{stamp.year}" if key == "year" else f"{stamp.year}-{stamp.month:02d}"
    if key == "name":  # only a plan's (/plan): "sort by name" as a sentence has always meant the order of a list
        first = filename[:1]
        return first.upper() if first.isalpha() else "0-9" if first.isdigit() else "Other"
    if key == "size":
        if size < MB:
            return "Small (under 1 MB)"
        return "Medium (1-100 MB)" if size < 100 * MB else "Large (over 100 MB)"
    raise ValueError(f"unknown sort key: {key}")


@dataclass(frozen=True)
class RenameRule:
    """A batch rename (D-079). The extension is always kept; rules apply to the name before it.
    kind: prefix | suffix | replace | number | date"""
    kind: str
    text: str = ""  # the prefix, suffix, text to find, or the base name for numbering
    replacement: str = ""  # replace only

    def describe(self) -> str:
        return {"prefix": f"add prefix '{self.text}'", "suffix": f"add suffix '{self.text}'",
                "replace": f"replace '{self.text}' with '{self.replacement}'",
                "number": f"number as '{self.text} 01', '{self.text} 02', ...",
                "date": "add the modified date (YYYY-MM-DD) in front"}[self.kind]


def new_name(rule: RenameRule, filename: str, index: int, count: int, modified_at: float, is_dir: bool = False) -> str:
    """The new name for the `index`-th (1-based) of `count` items. Folders have no extension to keep."""
    stem, extension = (filename, "") if is_dir else os.path.splitext(filename)
    if rule.kind == "prefix":
        stem = rule.text + stem
    elif rule.kind == "suffix":
        stem = stem + rule.text
    elif rule.kind == "replace":
        stem = stem.replace(rule.text, rule.replacement)
    elif rule.kind == "number":
        width = max(2, len(str(count)))
        stem = f"{rule.text} {index:0{width}d}" if rule.text else f"{index:0{width}d}"
    elif rule.kind == "date":
        stem = f"{datetime.fromtimestamp(modified_at):%Y-%m-%d} {stem}"
    else:
        raise ValueError(f"unknown rename rule: {rule.kind}")
    return stem + extension
