"""Data-root resolution (D-022).

Syami stores its index under %LOCALAPPDATA%\\Syami by default. SYAMI_HOME
overrides the location (tests, portable use). Paths are resolved at call time,
never at import time, so an override set by a caller or test always applies.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path

APP_DIR_NAME = "Syami"
SQLITE_FILENAME = "syami.db"
LANCEDB_DIRNAME = "lancedb"
LOGS_DIRNAME = "logs"


@dataclass(frozen=True)
class SyamiPaths:
    home: Path
    sqlite_path: Path
    lancedb_path: Path
    logs_dir: Path


def resolve_home(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env

    override = env.get("SYAMI_HOME", "").strip()
    if override:
        return Path(override)

    local_app_data = env.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / APP_DIR_NAME

    raise RuntimeError(
        "Cannot determine Syami's data location: set SYAMI_HOME or LOCALAPPDATA."
    )


def resolve_paths(env: Mapping[str, str] | None = None) -> SyamiPaths:
    home = resolve_home(env)
    return SyamiPaths(
        home=home,
        sqlite_path=home / SQLITE_FILENAME,
        lancedb_path=home / LANCEDB_DIRNAME,
        logs_dir=home / LOGS_DIRNAME,
    )


def default_sqlite_path() -> Path:
    return resolve_paths().sqlite_path


def default_lancedb_path() -> Path:
    return resolve_paths().lancedb_path


def data_root_for(db_path=None) -> Path:
    """The data folder of a SQLite file: where its index folders, settings.json and models live."""
    return Path(db_path if db_path is not None else default_sqlite_path()).resolve().parent
