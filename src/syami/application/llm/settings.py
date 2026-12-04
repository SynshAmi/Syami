"""The LLM's settings, under "llm" in Syami's settings.json (D-074, D-084).

- `enabled`: None until the owner chooses. Then the hardware default applies: off on machines with
  8 GB of RAM or less (D-074), on otherwise (ASSISTANT_TASKS_MODELS §14, working default).
- `device`: "auto" (an NVIDIA GPU with enough free memory, else the CPU), "cpu", or part of a device
  name.
- `idle_minutes`: unload after this long unused. **Working default 10**, until E22 measures the value
  (D-084 leaves it unset).
Other keys in the file (the mascot's) are kept.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path

from syami.infrastructure.runtime.paths import resolve_home

KEY = "llm"
DEFAULT_IDLE_MINUTES = 10
LOW_MEMORY_BYTES = 8.5 * 2**30  # "8 GB" machines report a little under 8 GiB usable; allow for that


@dataclass(frozen=True)
class LLMSettings:
    enabled: bool | None = None
    device: str = "auto"
    idle_minutes: float = DEFAULT_IDLE_MINUTES


def settings_path() -> Path:
    return resolve_home() / "settings.json"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_settings(path: Path | None = None) -> LLMSettings:
    raw = _read(path or settings_path()).get(KEY)
    if not isinstance(raw, dict):
        return LLMSettings()
    enabled = raw.get("enabled")
    device = raw.get("device")
    idle = raw.get("idle_minutes")
    return LLMSettings(enabled if isinstance(enabled, bool) else None,
                       device if isinstance(device, str) and device.strip() else "auto",
                       float(idle) if isinstance(idle, (int, float)) and idle > 0 else DEFAULT_IDLE_MINUTES)


def save_settings(settings: LLMSettings, path: Path | None = None) -> bool:
    """Write atomically, keeping every other key. False if it could not be written."""
    target = path or settings_path()
    data = _read(target)
    data[KEY] = {"enabled": settings.enabled, "device": settings.device, "idle_minutes": settings.idle_minutes}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(temporary, target)
        return True
    except OSError:
        return False
