r"""Setup action for visual search (M7, D-104): fetch the pinned CLIP files once into the Hugging Face cache.

    .venv\Scripts\python -m syami.infrastructure.vision --download
    .venv\Scripts\syami models import clip-vit-b-32-laion2b --yes

The only network use for visual search; `import` then checks every file against the catalog's SHA-256.
"""
import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m syami.infrastructure.vision")
    parser.add_argument("--download", action="store_true", help="download the pinned model files (about 609 MB)")
    args = parser.parse_args(argv)
    if not args.download:
        from syami.infrastructure.vision.encoder import model_folder

        folder = model_folder()
        print(f"Visual search model: {folder}" if folder else "Visual search model: not installed")
        return 0 if folder else 1
    from huggingface_hub import snapshot_download

    from syami.application.models.catalog import load_catalog
    from syami.infrastructure.vision.encoder import CATALOG_ID

    entry = load_catalog().get(CATALOG_ID)
    assert entry is not None
    folder = snapshot_download(entry.source["repository"], revision=entry.source["revision"],
                               allow_patterns=[f.path for f in entry.files])
    print(f"Downloaded to {folder}. Now run: syami models import {CATALOG_ID} --yes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
