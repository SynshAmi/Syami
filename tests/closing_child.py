"""A whole Syami window in its own process, for the closing tests: the real session loop, lane, publisher and
extraction processes; a deterministic embedder; keys typed from a script.

    python -m tests.closing_child <keys> <seconds allowed for closing> [slow | long-embed | long-hash | hang-extract]

SYAMI_HOME names the data. `SYAMI_TEST_BARRIER_*` can hold a step for longer than the limit. Prints what the user
sees, then CLOSED <seconds between typing and the end of the session>."""
import os
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))  # as pytest does for tests.search_env


def main() -> int:
    keys, limit = sys.argv[1].encode().decode("unicode_escape"), float(sys.argv[2])
    mode = sys.argv[3] if len(sys.argv) > 3 else ""
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from syami.application.documents import processing
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.documents.isolation import IsolatedExtractor
    from syami.interface import background, repl
    from syami.interface.console import make_console
    from tests.search_env import BagOfWordsEmbedder

    reached = threading.Event()

    class Embedder(BagOfWordsEmbedder):
        def embed_chunks(self, texts, *args, **kwargs):
            if mode == "slow":
                time.sleep(0.3)
            if mode == "long-embed":
                reached.set()
                time.sleep(120)
            if mode != "hang-extract":
                reached.set()
            return super().embed_chunks(texts, *args, **kwargs)

    if mode == "long-hash":
        def hashing(_path):
            reached.set()
            time.sleep(120)
        processing.DocumentProcessingService.__init__.__defaults__ = tuple(
            hashing if value is processing.calculate_file_hash else value
            for value in processing.DocumentProcessingService.__init__.__defaults__ or ())
    if mode == "hang-extract":
        IsolatedExtractor.__init__.__defaults__ = (120.0, "tests.extraction_targets:behave", 500)
        run = IsolatedExtractor.__call__

        def noted(self, document_id, source_path):
            reached.set()
            return run(self, document_id, source_path)
        IsolatedExtractor.__call__ = noted  # type: ignore[method-assign]
    repl._close.__defaults__ = (limit,)
    background.MODULE = "tests.background_child"
    os.environ["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    session = SessionCoordinator(embedder=Embedder())
    typed: list[float] = []
    with create_pipe_input() as pipe:
        def typist() -> None:
            while session.lane is None:
                time.sleep(0.02)
            deadline = time.monotonic() + 20
            while not reached.is_set() and not session.observing and time.monotonic() < deadline:
                time.sleep(0.05)  # (observing: another window prepares the files, nothing is embedded here)
            time.sleep(1.0)
            typed.append(time.monotonic())
            pipe.send_text(keys)
        threading.Thread(target=typist, daemon=True).start()
        code = repl.run_repl(make_console(file=sys.stdout, width=200, color_system=None), session,
                             session=PromptSession(input=pipe, output=DummyOutput(), key_bindings=repl._key_bindings()))
    print(f"CLOSED {time.monotonic() - typed[0]:.1f}", flush=True)
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main())
