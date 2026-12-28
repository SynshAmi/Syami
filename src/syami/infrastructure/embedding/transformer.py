"""The two small models Syami searches with, computed with numpy: all-MiniLM-L6-v2 for text, CLIP ViT-B/32 for photos.

They read the same pinned files as the libraries these models are usually run with (sentence-transformers, PyTorch) and
give the same vectors: tests/unit/test_transformer.py compares them with vectors those libraries made. Those libraries take
seconds to start and about 700 MB of disk; numpy and tokenizers are there anyway.

The words of all texts of a call lie one under the other in one table. What a layer does to each word alone is done in
blocks of rows, what the words of a text do together text by text, both on several cores. It needs numpy's own threads
off (OPENBLAS_NUM_THREADS, set in syami/__init__.py; without it the result is the same, only slower).
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import threading
from typing import Any

import numpy as np
from tokenizers import Tokenizer

_MOST = max(1, min(10, (os.cpu_count() or 2) * 5 // 8))
_THREADS = _MOST
_TABLE = 4096  # rows of one table at most: more texts are done one table after another

def read_tensors(path: Path, prefixes: tuple[str, ...] = ("",)) -> dict[str, np.ndarray]:
    """The 32-bit float tensors of a .safetensors file whose names start with one of `prefixes`."""
    tensors = {}
    with open(path, "rb") as stream:
        length = int.from_bytes(stream.read(8), "little")
        if not 0 < length < 100_000_000:
            raise OSError(f"{path.name} is not a safetensors file")
        for name, about in json.loads(stream.read(length)).items():
            if name != "__metadata__" and about["dtype"] == "F32" and name.startswith(prefixes):
                start, end = about["data_offsets"]
                stream.seek(8 + length + start)
                data = stream.read(end - start)
                if len(data) != end - start:
                    raise OSError(f"{path.name} is cut short")
                tensors[name] = np.frombuffer(data, dtype=np.float32).reshape(about["shape"])
    return tensors


_own = threading.local()


def _room(name: str, *shape: int) -> np.ndarray:
    """An array of this thread to compute in, used again and again: making large ones anew costs more than filling them."""
    size = math.prod(shape)
    have = getattr(_own, name, None)
    if have is None or have.size < size:
        have = np.empty(size, dtype=np.float32)
        setattr(_own, name, have)
    return have[:size].reshape(shape)


_ERF = [np.float32(a) for a in (1.061405429, -1.453152027, 1.421413741, -0.284496736, 0.254829592)]


def _gelu(x: np.ndarray) -> np.ndarray:
    """x times the share of a normal distribution below x, in place (Abramowitz and Stegun 7.1.26; error below 1e-6)."""
    size, t, tail = np.abs(x, out=_room("size", *x.shape)), _room("t", *x.shape), _room("tail", *x.shape)
    np.multiply(size, np.float32(0.3275911 / math.sqrt(2)), out=t)
    t += 1
    np.reciprocal(t, out=t)
    np.multiply(t, _ERF[0], out=tail)
    for factor in _ERF[1:]:
        tail += factor
        tail *= t
    np.multiply(x, x, out=t)
    t *= np.float32(-0.5)
    tail *= np.exp(t, out=t)
    tail *= size
    tail *= np.float32(-0.5)
    np.maximum(x, 0, out=x)
    x += tail
    return x


def use_threads(count: int) -> None:
    """How many cores the models of this process may use from now on."""
    global _THREADS
    _THREADS = max(1, min(_MOST, count))


_pool: ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()


def _each(work: Callable[[Any], None], parts: Sequence[Any]) -> None:
    """work(part) for every part, on several cores if there are several parts: each takes the next one when it is done."""
    global _pool
    todo = iter(parts)

    def help_out() -> None:
        for part in todo:
            work(part)
    helpers = min(_THREADS, len(parts)) - 1
    if helpers > 0:
        with _pool_lock:
            if _pool is None:
                _pool = ThreadPoolExecutor(_MOST, thread_name_prefix="embedding")
        waiting = []
        try:
            for _ in range(helpers):
                waiting.append(_pool.submit(help_out))
        except RuntimeError:  # Syami is closing: no more helpers, this thread does the rest
            pass
        help_out()
        for helper in waiting:
            helper.result()
    else:
        help_out()


def _blocks(rows: int) -> list[slice]:
    """Rows in pieces: large ones first (less overhead), small ones last (no core waits long for another)."""
    pieces, start = [], 0
    while start < rows:
        size = min(256, max(64, (rows - start) // (2 * _THREADS) // 64 * 64))
        pieces.append(slice(start, min(rows, start + size)))
        start += size
    return pieces


class _Encoder:
    """A stack of transformer layers. `before`: CLIP normalises each part's input, BERT its output."""

    def __init__(self, tensors: dict[str, np.ndarray], names: dict[str, str], layers: int, heads: int, eps: float, before: bool):
        def pair(layer: int, part: str) -> tuple[np.ndarray, np.ndarray]:
            name = names["layer"].format(layer) + names[part]
            return tensors[f"{name}.weight"].T, tensors[f"{name}.bias"]
        self._layers = [{part: pair(i, part) for part in names if part != "layer"} for i in range(layers)]
        self._heads, self._eps, self._before = heads, eps, before

    def norm(self, x: np.ndarray, weights: tuple[np.ndarray, np.ndarray], out: np.ndarray | None = None) -> np.ndarray:
        x = np.subtract(x, x.mean(-1, keepdims=True), out=out)
        x /= np.sqrt(np.einsum("...i,...i->...", x, x)[..., None] / x.shape[-1] + self._eps)
        x *= weights[0]
        x += weights[1]
        return x

    def __call__(self, x: np.ndarray, lengths: Sequence[int], ahead: bool = True) -> None:
        """Changes `x` in place: the rows of all texts, the first `lengths[0]` of them the first text's. `ahead`: a word
        sees those after it."""
        ends = np.cumsum(lengths).tolist()
        texts = [slice(end - length, end) for end, length in zip(ends, lengths)]
        blocks = _blocks(len(x))
        query, key, value, seen = (np.empty_like(x) for _ in range(4))
        share = self._heads // 3 if len(x) > 64 else self._heads  # small enough that no core waits long for another
        heads = [(text, slice(i, i + share)) for text in texts for i in range(0, self._heads, share)]

        def ask(layer: dict, block: slice) -> None:
            rows = x[block]
            if self._before:
                rows = self.norm(rows, layer["norm1"], _room("rows", *rows.shape))
            for table, part in ((query, "query"), (key, "key"), (value, "value")):
                np.matmul(rows, layer[part][0], out=table[block])
                table[block] += layer[part][1]

        def attend(part: tuple[slice, slice]) -> None:
            text, some = part
            length = text.stop - text.start
            q, k, v, out = (t[text].reshape(length, self._heads, -1).transpose(1, 0, 2)[some] for t in (query, key, value, seen))
            scores = np.matmul(q, k.transpose(0, 2, 1), out=_room("scores", len(q), length, length))
            scores *= np.float32(q.shape[-1] ** -0.5)
            if not ahead:
                scores += np.triu(np.full((length, length), -1e9, dtype=np.float32), 1)
            scores -= scores.max(-1, keepdims=True)
            np.exp(scores, out=scores)
            scores /= scores.sum(-1, keepdims=True)
            out[...] = np.matmul(scores, v, out=_room("mixed", *v.shape))

        def think(layer: dict, block: slice) -> None:
            def widen(rows: np.ndarray) -> np.ndarray:
                wide = np.matmul(rows, layer["fc1"][0], out=_room("wide", len(rows), len(layer["fc1"][1])))
                wide += layer["fc1"][1]
                narrow = np.matmul(_gelu(wide), layer["fc2"][0], out=_room("narrow", *rows.shape))
                narrow += layer["fc2"][1]
                return narrow
            rows = x[block]  # changed in place
            thought = np.matmul(seen[block], layer["out"][0], out=_room("thought", *rows.shape))
            thought += layer["out"][1]
            rows += thought
            if self._before:
                rows += widen(self.norm(rows, layer["norm2"], thought))
            else:
                self.norm(rows, layer["norm1"], rows)
                rows += widen(rows)
                self.norm(rows, layer["norm2"], rows)

        _each(lambda block: ask(self._layers[0], block), blocks)
        for layer, following in zip(self._layers, [*self._layers[1:], None]):
            _each(attend, heads)

            def rest(block: slice, layer: dict = layer, following: dict | None = following) -> None:
                think(layer, block)
                if following is not None:
                    ask(following, block)
            _each(rest, blocks)


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def _tables(lengths: Sequence[int]) -> Iterator[range]:
    """The texts that go into one table, table by table."""
    start = rows = 0
    for i, length in enumerate(lengths):
        if rows and rows + length > _TABLE:
            yield range(start, i)
            start, rows = i, 0
        rows += length
    if rows:
        yield range(start, len(lengths))


def read_tokenizer(folder: str | Path) -> Tokenizer:
    tokenizer = Tokenizer.from_str((Path(folder) / "tokenizer.json").read_text(encoding="utf-8"))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    return tokenizer


class TextModel:
    """all-MiniLM-L6-v2 (BERT, mean of the word vectors, unit length) from its folder."""

    _NAMES = {"layer": "encoder.layer.{}.", "query": "attention.self.query", "key": "attention.self.key",
              "value": "attention.self.value", "out": "attention.output.dense", "norm1": "attention.output.LayerNorm",
              "fc1": "intermediate.dense", "fc2": "output.dense", "norm2": "output.LayerNorm"}

    def __init__(self, folder: str | Path):
        folder = Path(folder)
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.max_length = json.loads((folder / "sentence_bert_config.json").read_text(encoding="utf-8"))["max_seq_length"]
        tensors = read_tensors(folder / "model.safetensors")
        self._tokenizer = read_tokenizer(folder)
        self._words = tensors["embeddings.word_embeddings.weight"]
        self._places = tensors["embeddings.position_embeddings.weight"] + tensors["embeddings.token_type_embeddings.weight"][0]
        self._first = tensors["embeddings.LayerNorm.weight"], tensors["embeddings.LayerNorm.bias"]
        self._encoder = _Encoder(tensors, self._NAMES, config["num_hidden_layers"], config["num_attention_heads"],
                                 config["layer_norm_eps"], before=False)

    def count_tokens(self, text: str) -> int:
        """Word pieces in `text`, without the start and end markers."""
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)

    def encode(self, texts: list[str]) -> np.ndarray:
        """One unit vector per text; what is longer than the model reads is cut."""
        tokens = [e.ids if len(e.ids) <= self.max_length else e.ids[:self.max_length - 1] + e.ids[-1:]
                  for e in self._tokenizer.encode_batch(texts)]

        out = np.empty((len(texts), self._words.shape[1]), dtype=np.float32)
        for table in _tables([len(ids) for ids in tokens]):
            lengths = [len(tokens[i]) for i in table]
            x = self._words[[word for i in table for word in tokens[i]]]
            x += self._places[np.concatenate([np.arange(length) for length in lengths])]
            x = self._encoder.norm(x, self._first)
            self._encoder(x, lengths)
            out[table.start:table.stop] = np.add.reduceat(x, np.cumsum([0, *lengths[:-1]])) / np.array(lengths, np.float32)[:, None]
        return _unit(out)


class ImageTextModel:
    """CLIP ViT-B/32 from its folder: photos and text as unit vectors in one space. Each half is read when first used."""

    _NAMES = {"query": "self_attn.q_proj", "key": "self_attn.k_proj", "value": "self_attn.v_proj", "out": "self_attn.out_proj",
              "norm1": "layer_norm1", "fc1": "mlp.fc1", "fc2": "mlp.fc2", "norm2": "layer_norm2"}

    def __init__(self, folder: str | Path):
        self._folder = Path(folder)
        self._config = json.loads((self._folder / "config.json").read_text(encoding="utf-8"))
        self._halves: dict[str, tuple[dict[str, np.ndarray], _Encoder]] = {}
        self._tokenizer: Tokenizer | None = None
        self._lock = threading.Lock()

    def _half(self, kind: str) -> tuple[dict[str, np.ndarray], _Encoder]:
        with self._lock:
            if kind not in self._halves:
                config = self._config[f"{kind}_config"]
                tensors = read_tensors(self._folder / "model.safetensors", (f"{kind}_model.", "text_projection" if kind == "text" else "visual_projection"))
                self._halves[kind] = tensors, _Encoder(tensors, {"layer": f"{kind}_model.encoder.layers.{{}}.", **self._NAMES},
                                                       config["num_hidden_layers"], config["num_attention_heads"],
                                                       config["layer_norm_eps"], before=True)
            return self._halves[kind]

    def encode_text(self, texts: list[str]) -> np.ndarray:
        tensors, encoder = self._half("text")
        if self._tokenizer is None:
            self._tokenizer = read_tokenizer(self._folder)
        longest = self._config["text_config"]["max_position_embeddings"]
        tokens = [e.ids if len(e.ids) <= longest else e.ids[:longest - 1] + e.ids[-1:] for e in self._tokenizer.encode_batch(texts)]

        out = np.empty((len(texts), self._config["projection_dim"]), dtype=np.float32)
        for table in _tables([len(ids) for ids in tokens]):
            lengths = [len(tokens[i]) for i in table]
            x = tensors["text_model.embeddings.token_embedding.weight"][[word for i in table for word in tokens[i]]]
            x += tensors["text_model.embeddings.position_embedding.weight"][np.concatenate([np.arange(length) for length in lengths])]
            encoder(x, lengths, ahead=False)
            # a text is what its (first) end mark holds, the highest number there is
            ends = [start + tokens[i].index(max(tokens[i])) for i, start in zip(table, np.cumsum([0, *lengths[:-1]]).tolist())]
            last = encoder.norm(x[ends], (tensors["text_model.final_layer_norm.weight"], tensors["text_model.final_layer_norm.bias"]))
            out[table.start:table.stop] = last @ tensors["text_projection.weight"].T
        return _unit(out)

    def _pixels(self, image: Any) -> np.ndarray:
        """The middle square of an RGB image at the model's size, as (squares, values of one square)."""
        from PIL import Image

        size, patch = self._config["vision_config"]["image_size"], self._config["vision_config"]["patch_size"]
        width, height = image.size
        short = min(width, height)
        image = image.resize((int(size * width / short), int(size * height / short)), Image.Resampling.BICUBIC)
        left, top = (image.width - size) // 2, (image.height - size) // 2
        pixels = np.asarray(image, dtype=np.float32)[top:top + size, left:left + size] / 255
        pixels = (pixels - np.array([0.48145466, 0.4578275, 0.40821073], np.float32)) / np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
        side = size // patch
        return pixels.transpose(2, 0, 1).reshape(3, side, patch, side, patch).transpose(1, 3, 0, 2, 4).reshape(side * side, -1)

    def encode_images(self, images: list[Any]) -> np.ndarray:
        """`images`: RGB images of Pillow."""
        tensors, encoder = self._half("vision")
        first = tensors["vision_model.embeddings.class_embedding"]
        patches = tensors["vision_model.embeddings.patch_embedding.weight"].reshape(len(first), -1).T

        def norm(x: np.ndarray, name: str) -> np.ndarray:
            return encoder.norm(x, (tensors[f"vision_model.{name}.weight"], tensors[f"vision_model.{name}.bias"]))

        rows = len(tensors["vision_model.embeddings.position_embedding.weight"])
        x = np.empty((len(images), rows, len(first)), dtype=np.float32)

        def read(i: int) -> None:
            x[i, 0], x[i, 1:] = first, self._pixels(images[i]) @ patches
            x[i] = norm(x[i] + tensors["vision_model.embeddings.position_embedding.weight"], "pre_layrnorm")
        _each(read, range(len(images)))
        encoder(x.reshape(-1, len(first)), [rows] * len(images))
        return _unit(norm(x[:, 0], "post_layernorm") @ tensors["visual_projection.weight"].T)
