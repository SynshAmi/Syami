# pyrefly: ignore-errors
"""M7 visual search (D-104) through the session, with a deterministic fake encoder: image vectors per document
and model, re-encoded when the file changes, undecodable files recorded once, "photos of ..." and "similar to"
as ranked visual sets, and an honest answer when the model is not installed. The real CLIP model is exercised
by test_clip_model_smoke (skipped when it is not installed)."""
from __future__ import annotations

import io
import os
import time

import numpy as np
import pytest

from syami.application.images import encode_pending, pending, visual_query
from syami.application.session.coordinator import Message, SearchOutcome, SessionCoordinator
from syami.infrastructure.vision.encoder import NOT_WANTED
from syami.interface.console import make_console
from syami.interface.render import render
from tests.search_env import SearchEnv

TOPICS = ("beach", "dog", "receipt")


def _vector(text: str) -> np.ndarray:
    v = np.array([1.0 if t in text.lower() else 0.0 for t in TOPICS] + [0.1], dtype=np.float32)
    return v / np.linalg.norm(v)


class FakeEncoder:
    model_id = "fake-clip"

    def __init__(self):
        self.encoded: list[str] = []

    def encode_text(self, texts):
        return np.vstack([_vector(t) for t in texts])

    def encode_images(self, paths, wanted=lambda path: True):
        out = []
        for path in paths:
            if not wanted(path):
                out.append((path, None, NOT_WANTED))
                continue
            self.encoded.append(os.path.basename(path))
            if open(path, "rb").read().startswith(b"BROKEN"):
                out.append((path, None, "could not be decoded (UnidentifiedImageError)"))
            else:
                out.append((path, _vector(os.path.basename(path)), None))
        return out


@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    env.write("Photos/beach_sunset.jpg", b"jpeg bytes 1")
    env.write("Photos/beach_walk.png", b"png bytes 2")
    env.write("Photos/dog_park.jpg", b"jpeg bytes 3")
    env.write("Photos/broken.jpg", b"BROKEN")
    env.write("Notes/beach_trip_plan.txt", "plan for the beach trip")
    env.index()
    return env


def make_session(env, vision):
    s = SessionCoordinator(env.db, embedder=env.embedder, background=False, vision=vision)
    s.start()
    return s


def turn(session, text):
    outcome = session.handle(session.route(text))
    render(make_console(file=io.StringIO(), width=90), outcome)
    return outcome


def test_visual_query_forms():
    assert visual_query("photos of a beach at sunset") == "a beach at sunset"
    assert visual_query("show me pictures with dogs") == "dogs"
    assert visual_query("find screenshots of an error dialog?") == "an error dialog"
    assert visual_query("beach trip plan") is None and visual_query("photo editing notes") is None


def test_encoding_is_per_model_redone_on_change_and_broken_files_recorded_once(env):
    encoder = FakeEncoder()
    assert {os.path.basename(p) for _, p, _, _ in pending(env.db, "fake-clip")} == \
        {"beach_sunset.jpg", "beach_walk.png", "dog_park.jpg", "broken.jpg"}  # images only, not the .txt
    assert encode_pending(env.db, encoder) == 4
    assert pending(env.db, "fake-clip") == [] and len(pending(env.db, "other-model")) == 4
    assert encode_pending(env.db, encoder) == 0  # the broken file is not retried
    path = env.root / "Photos" / "dog_park.jpg"
    path.write_bytes(b"jpeg bytes 3, edited")
    later = time.time() + 5
    os.utime(path, (later, later))
    env.index()
    assert [os.path.basename(p) for _, p, _, _ in pending(env.db, "fake-clip")] == ["dog_park.jpg"]


def test_photos_of_returns_a_ranked_visual_set_and_similar_works(env):
    session = make_session(env, FakeEncoder())
    try:
        found = turn(session, "photos of a beach")
        assert isinstance(found, SearchOutcome) and found.result_set.kind == "ranked"
        assert found.result_set.derivation == 'visual matches for "a beach"'
        names = [os.path.basename(r.document.path) for r in found.result_set.items]
        assert set(names[:2]) == {"beach_sunset.jpg", "beach_walk.png"} and "broken.jpg" not in names
        assert "beach_trip_plan.txt" not in names  # documents are not visual matches
        similar = turn(session, "similar to 1")
        assert isinstance(similar, SearchOutcome) and similar.result_set.derivation.startswith("images similar to")
        assert os.path.basename(similar.result_set.items[0].document.path) in ("beach_sunset.jpg", "beach_walk.png")
        assert turn(session, "move them to D:\\x").data["code"] == "ranked_all"  # visual sets are never "all"
    finally:
        session.shutdown()


def test_without_the_model_search_stays_a_document_search(env):
    session = make_session(env, None)
    try:
        assert isinstance(turn(session, "photos of a beach"), SearchOutcome)  # an ordinary search, no error
        assert turn(session, "/visual a beach") == Message("vision_missing")
    finally:
        session.shutdown()


def test_clip_model_smoke(tmp_path):
    from syami.infrastructure.vision.encoder import ClipEncoder, installed

    if not installed():
        pytest.skip("the CLIP model is not installed on this computer (/models import clip-vit-b-32-laion2b)")
    from PIL import Image

    red, blue = tmp_path / "red.png", tmp_path / "blue.png"
    Image.new("RGB", (64, 64), (220, 20, 20)).save(red)
    Image.new("RGB", (64, 64), (20, 20, 220)).save(blue)
    (tmp_path / "bad.jpg").write_bytes(b"not an image")
    encoder = ClipEncoder()
    results = encoder.encode_images([str(red), str(blue), str(tmp_path / "bad.jpg")])
    assert results[2][1] is None and "decoded" in results[2][2]
    text = encoder.encode_text(["a red square", "a blue square"])
    assert float(results[0][1] @ text[0]) > float(results[0][1] @ text[1])
    assert float(results[1][1] @ text[1]) > float(results[1][1] @ text[0])
