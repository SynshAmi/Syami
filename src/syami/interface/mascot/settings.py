"""The mascot's persistent setting (D-089): how Syami appears, kept between sessions.

Stored in `settings.json` in Syami's data folder (%LOCALAPPDATA%\\Syami, or SYAMI_HOME), under the key
"mascot". Presentation only: no other part of Syami reads it. A missing, unreadable or invalid file
gives the defaults; saving merges into the file (other keys are kept) and replaces it atomically.

- `mode`: "full" (the start-up sprite beside the greeting), "compact" (default: a small face) or "off".
- `style`: "auto" (half blocks where the terminal supports colour and Unicode, else plain text),
  "blocks" or "ascii".
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path

from syami.infrastructure.runtime.paths import resolve_home

logger = logging.getLogger(__name__)

MODES = ("full", "compact", "off")
STYLES = ("auto", "blocks", "ascii")
FILENAME = "settings.json"


@dataclass(frozen=True)
class MascotSettings:
    mode: str = "compact"
    style: str = "auto"


def settings_path() -> Path:
    return resolve_home() / FILENAME


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, ValueError) as error:
        logger.warning("Settings file unreadable (%s); using defaults.", type(error).__name__)
        return {}
    return data if isinstance(data, dict) else {}


def load_settings(path: Path | None = None) -> MascotSettings:
    try:
        path = path or settings_path()
    except RuntimeError:  # no data folder can be determined: defaults
        return MascotSettings()
    section = _read(path).get("mascot")
    if not isinstance(section, dict):
        return MascotSettings()
    mode = section.get("mode") if section.get("mode") in MODES else MascotSettings.mode
    style = section.get("style") if section.get("style") in STYLES else MascotSettings.style
    return MascotSettings(mode, style)


def save_settings(settings: MascotSettings, path: Path | None = None) -> bool:
    """Write the setting; False (logged) when it could not be saved."""
    if settings.mode not in MODES or settings.style not in STYLES:
        raise ValueError(f"invalid mascot setting {settings}")
    try:
        path = path or settings_path()
        data = _read(path)
        data["mascot"] = {"mode": settings.mode, "style": settings.style}
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
        return True
    except (OSError, RuntimeError) as error:
        logger.warning("Could not save the mascot setting (%s).", type(error).__name__)
        return False
