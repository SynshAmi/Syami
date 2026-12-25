"""What tests/data/transformer_reference.npz holds the vectors of: made on 2026-12-25 with sentence-transformers 5.7.0,
transformers 5.15.0 and torch 2.13.0, which Syami used until then, from the same pinned model files."""
from PIL import Image

_WORDS = "the kalman filter estimates a hidden state from noisy measurements while raft elects a leader and invoices are due in march"
TEXTS = ["notes about kalman filters", "", "x", "  spaces \n\t and tabs  ", "naïve café ☕ 東京 résumé", "हिन्दी में फ़ाइल", "🙂🙂",
         "A" * 600, "a\x00b", "ｆｕｌｌ width", "don't [SEP] stop [MASK] </s>", "def main(argv: list[str]) -> int:\n    return 0",
         "2026-12-25, 1,234.50 €", *(" ".join((_WORDS + " ").split()[i:] * n) for i, n in enumerate((2, 5, 9, 14, 20, 60)))]
QUERIES = ["a photo of a beach", "A Red   Square!!", "", "日本 cat", "<|endoftext|> dog", "it's the dog's 2024 photo", "word " * 120, "🙂 smile"]


def images() -> list[Image.Image]:
    """Colours that change smoothly, in sizes that are cut and scaled differently."""
    small = Image.new("RGB", (6, 5))
    small.putdata([((i * 47) % 256, (i * 91) % 256, (i * 23) % 256) for i in range(30)])
    return [small.resize(size, Image.Resampling.BILINEAR) for size in ((224, 224), (640, 480), (481, 640), (1500, 200), (50, 61), (225, 224), (1, 1))]
