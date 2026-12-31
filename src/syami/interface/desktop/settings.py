"""How the desktop window looks: its own small file (`desktop.json` in Syami's data folder), so it never touches the
preferences the assistant uses. Holds no file names, searches or conversations."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from syami.infrastructure.runtime.paths import resolve_home
from syami.interface.desktop.hotkey import parse

logger = logging.getLogger(__name__)

MODES = ("system", "dark", "light")
DEFAULTS: dict[str, Any] = {"mode": "system", "dragon": True, "dragon_home": True, "themes": True, "themes_open": True, "left_width": 236, "right_width": 372,
                            "left_open": True, "right_open": True, "window_width": 1280, "window_height": 820, "maximized": False,
                            "model_asked": False,  # whether the first start's question about the language model was answered
                            "speed_asked": False,  # whether the notice about reading gently was answered
                            "quick": "open", "quick_keys": "Ctrl+Shift+Space",  # the quick search: off, while Syami is open, or always
                            "rooms": 1,  # how many workspaces there were: the window's first moment has a place for each
                            "large_kept": []}  # large folders the user wants read, as short hashes: this file holds no names
WIDTHS = {"left_width": (180, 360), "right_width": (320, 560), "window_width": (640, 10_000), "window_height": (400, 10_000)}


def settings_path() -> Path:
    return resolve_home() / "desktop.json"


def hidden_themes(changed: list[list[int]] | None = None) -> list[list[int]]:
    """The themes the user hid, each as the numbers of its files in the index (no names). A damaged file hides none."""
    path = resolve_home() / "desktop-themes.json"
    if changed is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".json.new")
        partial.write_text(json.dumps({"hidden": changed}), encoding="utf-8")
        os.replace(partial, path)
        return changed
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))["hidden"]
        return [[int(i) for i in group] for group in saved]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def kept_examples(changed: dict[str, list[list[int]]] | None = None) -> dict[str, list[list[int]]]:
    """By workspace number: which of the example searches found files when last counted, as their places in the list of
    them (no names). A damaged file keeps none."""
    path = resolve_home() / "desktop-examples.json"
    if changed is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".json.new")
        partial.write_text(json.dumps(changed), encoding="utf-8")
        os.replace(partial, path)
        return changed
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): [[int(a), int(b)] for a, b in v] for k, v in saved.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _valid(key: str, value: Any) -> bool:
    if key == "mode":
        return value in MODES
    if key == "quick":
        return value in ("off", "open", "always")
    if key == "quick_keys":
        return isinstance(value, str) and parse(value) is not None
    if key in WIDTHS:
        low, high = WIDTHS[key]
        return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
    if key == "rooms":
        return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 99
    if key == "large_kept":
        return isinstance(value, list) and len(value) <= 500 and all(isinstance(v, str) and len(v) <= 16 for v in value)
    return key in DEFAULTS and isinstance(value, bool)


def load(path: Path | None = None) -> dict[str, Any]:
    """The saved settings over the defaults. A missing or damaged file, or a bad value, falls back to the default."""
    try:
        raw = json.loads((path or settings_path()).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(DEFAULTS)
    except (OSError, ValueError) as error:
        logger.warning("The desktop settings could not be read (%s); using the defaults.", type(error).__name__)
        return dict(DEFAULTS)
    saved = raw if isinstance(raw, dict) else {}
    if "dragon" in saved:  # until 1.0.1 one switch was for both
        saved = {"dragon_home": saved["dragon"], **saved}
    return {**DEFAULTS, **{key: value for key, value in saved.items() if _valid(key, value)}}


def save(changes: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Apply `changes` and return the settings now in force. Raises ValueError for an unknown setting or value."""
    for key, value in changes.items():
        if not _valid(key, value):
            raise ValueError(f"not a desktop setting: {key}")
    target = path or settings_path()
    settings = {**load(target), **changes}
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".json.new")
    partial.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    os.replace(partial, target)  # Syami's own file, never a user's
    return settings
