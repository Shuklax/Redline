"""Embedding providers.

`HashingEmbedder` is an offline, deterministic embedder (signed feature hashing over
words and character 4-grams). It needs no API key, so alignment, retrieval and CI all
work out of the box. Swap in a hosted model with REDLINE_EMBEDDER=openai:<model>; the
vector size stays fixed (REDLINE_EMBEDDING_DIM) so the pgvector column never changes.
"""

from __future__ import annotations

import math
import zlib
from typing import Protocol

import numpy as np

from .text import words


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder:
    def __init__(self, dim: int = 256):
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _features(self, text: str) -> list[str]:
        toks = words(text)
        feats = [f"w:{t}" for t in toks]
        feats += [f"b:{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
        for t in toks:
            padded = f"#{t}#"
            feats += [f"c:{padded[i:i + 4]}" for i in range(max(1, len(padded) - 3))]
        return feats

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            counts: dict[int, float] = {}
            for f in self._features(text):
                h = zlib.crc32(f.encode())
                idx = h % self.dim
                sign = 1.0 if (h >> 31) & 1 else -1.0
                counts[idx] = counts.get(idx, 0.0) + sign
            for idx, v in counts.items():
                out[row, idx] = math.copysign(1 + math.log(abs(v)), v) if v else 0.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return out / norms


class OpenAIEmbedder:
    def __init__(self, model: str = "text-embedding-3-small", dim: int = 256):
        from openai import OpenAI

        self.client = OpenAI()
        self.model = model
        self.dim = dim
        self.name = f"openai:{model}-{dim}"

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs: list[list[float]] = []
        for i in range(0, len(texts), 256):
            resp = self.client.embeddings.create(model=self.model, input=texts[i : i + 256], dimensions=self.dim)
            vecs.extend(d.embedding for d in resp.data)
        arr = np.array(vecs, dtype=np.float32)
        return arr / np.maximum(np.linalg.norm(arr, axis=1, keepdims=True), 1e-9)


def get_embedder(spec: str, dim: int) -> Embedder:
    if spec == "hashing":
        return HashingEmbedder(dim)
    if spec.startswith("openai:"):
        return OpenAIEmbedder(spec.split(":", 1)[1], dim)
    raise ValueError(f"Unknown embedder: {spec}")
