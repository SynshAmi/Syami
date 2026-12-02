"""Model setup (D-057): `python -m syami.infrastructure.embedding --download` fetches the embedding
model once; `--check` reports whether it is installed. Indexing and search never download."""
import argparse
import sys

from syami.infrastructure.embedding.embedder import (
    DEFAULT_MODEL,
    EmbeddingModelUnavailable,
    SentenceTransformerEmbedder,
    download_model,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m syami.infrastructure.embedding")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--download", action="store_true", help="download the embedding model (uses the network)")
    action.add_argument("--check", action="store_true", help="check that the model is installed (no network)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args(argv)
    if args.download:
        download_model(args.model)
        print(f"Downloaded '{args.model}'.")
    try:
        SentenceTransformerEmbedder(args.model).embed_text("check")  # offline load
    except EmbeddingModelUnavailable as error:
        print(error, file=sys.stderr)
        return 1
    print(f"'{args.model}' is installed and loads without network access.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
