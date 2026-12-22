"""Data-root resolution (D-022).

Syami stores its index under %LOCALAPPDATA%\\Syami by default. SYAMI_HOME
overrides the location (tests, portable use). Paths are resolved at call time,
never at import time, so an override set by a caller or test always applies.

A development checkout (the code runs from a git clone: a `.git` beside `src`)
defaults to %LOCALAPPDATA%\\Syami-dev instead, so development runs never read or
change the data of an installed copy. A release ZIP has no `.git`.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path

APP_DIR_NAME = "Syami"
DEV_DIR_NAME = "Syami-dev"
CODE_ROOT = Path(__file__).resolve().parents[4]  # the folder holding src\syami: a checkout or an unpacked release
SQLITE_FILENAME = "syami.db"
LANCEDB_DIRNAME = "lancedb"
LOGS_DIRNAME = "logs"


@dataclass(frozen=True)
class SyamiPaths:
    home: Path
    sqlite_path: Path
    lancedb_path: Path
    logs_dir: Path


def is_development_checkout(root: Path = CODE_ROOT) -> bool:
    """True when the code runs from a git checkout (`.git` is a folder, or a file in a git worktree)."""
    return (root / ".git").exists()


def resolve_home(env: Mapping[str, str] | None = None, development: bool | None = None) -> Path:
    env = os.environ if env is None else env

    override = env.get("SYAMI_HOME", "").strip()
    if override:
        return Path(override)

    local_app_data = env.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        if development is None:
            development = is_development_checkout()
        return Path(local_app_data) / (DEV_DIR_NAME if development else APP_DIR_NAME)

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
