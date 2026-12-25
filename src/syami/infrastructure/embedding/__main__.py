"""Model setup (D-057, D-134): `--download` installs the search model (verified, into Syami's model store; setup
uses the copy in the release ZIP instead); `--check` reports whether it loads offline. Indexing and search never
download."""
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
    parser.add_argument("--own", action="store_true", help="with --check: only Syami's own verified copy counts")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args(argv)
    if args.download:
        download_model()
        print(f"Downloaded '{args.model}'.")
    try:
        embedder = SentenceTransformerEmbedder(args.model)
        embedder.embed_text("check")  # offline load
    except EmbeddingModelUnavailable as error:
        print(error, file=sys.stderr)
        return 1
    if args.own and embedder.source != "store":
        print(f"'{args.model}' loads from another program's copy; Syami has none of its own.", file=sys.stderr)
        return 2
    print(f"'{args.model}' is installed and loads without network access.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
