# pyrefly: ignore [missing-import]
import os

# Syami computes on several cores itself (infrastructure/embedding/transformer.py): numpy's own threads would only compete.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
