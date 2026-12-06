"""Syami's settings.json: one file, one section per owner ("llm", "mascot", "preferences").

Every writer updates only its own section through `update_section`: the other sections are kept, the file is
replaced atomically, and a file that exists but cannot be read (damaged JSON, not a JSON object, unreadable) is
never overwritten, so a write can never silently lose the other settings (D-111).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def read(path: Path) -> dict | None:
    """The settings: {} when there is no file; None when it exists but cannot be read as a JSON object."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def update_section(path: Path, key: str, value: Any) -> str | None:
    """Write one section, keeping all others. None on success, else why nothing was written."""
    data = read(path)
    if data is None:
        return "the settings file exists but can't be read, so it was left as it is"
    data[key] = value
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        return f"the settings file couldn't be written ({error.strerror or error})"
    return None
