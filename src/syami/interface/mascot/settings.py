"""The mascot's persistent setting, under "mascot" in Syami's settings.json (presentation only).

- `shown`: True, or False after `/mascot off` (or `/mascot sleep`).
- `style`: "auto" (Sixel where the terminal supports it, else half blocks, else text), "sixel", "blocks"
  or "text".
A missing or invalid file gives the defaults; saving keeps every other key and replaces the file
atomically. Settings from the earlier design are read sensibly (mode "off" means hidden).
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path

from syami.infrastructure.runtime.paths import resolve_home

logger = logging.getLogger(__name__)

STYLES = ("auto", "sixel", "blocks", "text")
FILENAME = "settings.json"


@dataclass(frozen=True)
class MascotSettings:
    shown: bool = True
    style: str = "auto"


def settings_path() -> Path:
    return resolve_home() / FILENAME


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_settings(path: Path | None = None) -> MascotSettings:
    raw = _read(path or settings_path()).get("mascot")
    if not isinstance(raw, dict):
        return MascotSettings()
    shown = raw.get("shown")
    if not isinstance(shown, bool):
        shown = raw.get("mode") != "off"  # the earlier design's setting
    style = raw.get("style")
    style = "text" if style == "ascii" else style
    return MascotSettings(shown, style if isinstance(style, str) and style in STYLES else "auto")


def save_settings(settings: MascotSettings, path: Path | None = None) -> bool:
    target = path or settings_path()
    data = _read(target)
    data["mascot"] = {"shown": settings.shown, "style": settings.style}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(temporary, target)
        return True
    except OSError as error:
        logger.warning("The mascot setting could not be saved (%s).", type(error).__name__)
        return False
