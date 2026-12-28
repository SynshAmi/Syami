"""Search in pictures: icons stay out, and a picture that only comes closest is not called a match (2026-12-28)."""
import numpy as np
import pytest
from PIL import Image

from syami.application import images


class Encoder:
    model_id = "fake"

    def __init__(self):
        self.asked = []

    def encode_text(self, texts):
        self.asked += texts
        return np.array([[1.0]], dtype=np.float32)


@pytest.fixture
def shown(tmp_path, monkeypatch):
    def set_up(scores):
        meta = []
        for i, (name, side, _) in enumerate(scores):
            Image.new("RGB", (side, side), "red").save(tmp_path / name)
            meta.append((i, str(tmp_path / name)))
        matrix = np.array([[score] for *_, score in scores], dtype=np.float32)
        monkeypatch.setattr(images, "_vectors", lambda *_: (meta, matrix))
        encoder = Encoder()
        found = images.search_text(None, encoder, "a road")
        assert encoder.asked == ["a photo of a road"]
        return [(scores[m.document_id][0], m.clear) for m in found]
    return set_up


def test_an_icon_is_never_what_a_picture_shows(shown):
    assert shown([("edit.png", 16, 0.4), ("big_icon.png", 128, 0.35), ("road.png", 640, 0.3)]) == [("road.png", True)]


def test_the_closest_pictures_are_marked_as_only_that(shown):
    assert shown([("lake.png", 640, 0.2), ("party.png", 640, 0.1), ("street.png", 640, 0.22)]) == [("street.png", False), ("lake.png", False)]


def test_a_file_that_is_gone_is_no_icon(tmp_path):
    assert not images._is_icon(str(tmp_path / "gone.png"))
