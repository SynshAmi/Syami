"""The model catalog shipped with Syami (ASSISTANT_TASKS_MODELS §13.2; D-065).

`catalog.json`, next to this module, lists every model Syami can install, each file pinned by
relative path, size and SHA-256. There is no remote catalog and no automatic update: a new model
version arrives with a new Syami version.
"""
from __future__ import annotations

import json
from pathlib import Path

from syami.domain.model_catalog import Catalog, CatalogError, parse_catalog

CATALOG_PATH = Path(__file__).with_name("catalog.json")


def load_catalog(path: Path = CATALOG_PATH) -> Catalog:
    try:
        return parse_catalog(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise CatalogError(f"the model catalog cannot be read ({type(error).__name__})") from error
