"""The hidden process that goes on indexing after a window closed (syami/interface/background.py), with the tests'
deterministic embedder in place of the installed model. Not a test module."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))  # as pytest does for tests.search_env

if __name__ == "__main__":
    from syami.application.session import coordinator
    from syami.interface import background
    from tests.search_env import BagOfWordsEmbedder

    coordinator._default_embedder = BagOfWordsEmbedder
    sys.exit(background.main())
