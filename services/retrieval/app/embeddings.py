"""Embedding backends — hash (default) or optional sentence-transformers."""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod

import numpy as np

from packages.core.settings import Settings


TOKEN_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text)]


class Embedder(ABC):
    dim: int

    @abstractmethod
    def embed(self, text: str) -> list[float]:
        raise NotImplementedError

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class HashEmbedder(Embedder):
    """Deterministic bag-of-tokens hash embedding — no model download required."""

    def __init__(self, dim: int = 384):
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float64)
        tokens = tokenize(text)
        if not tokens:
            return vec.tolist()
        for tok in tokens:
            h = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if h[4] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(float(np.dot(vec, vec))) or 1.0
        vec /= norm
        return vec.tolist()


class SentenceTransformerEmbedder(Embedder):
    def __init__(self, model_name: str = "BAAI/bge-m3", dim: int = 384):
        from sentence_transformers import SentenceTransformer  # type: ignore

        self._model = SentenceTransformer(model_name)
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = self._model.encode(text, normalize_embeddings=True)
        arr = np.asarray(vec, dtype=np.float64).flatten()
        if arr.shape[0] != self.dim:
            # pad/truncate for consistent index dim
            out = np.zeros(self.dim, dtype=np.float64)
            n = min(self.dim, arr.shape[0])
            out[:n] = arr[:n]
            norm = math.sqrt(float(np.dot(out, out))) or 1.0
            out /= norm
            return out.tolist()
        return arr.tolist()


def embedder_from_settings(settings: Settings) -> Embedder:
    # Prefer hash for zero-download demo; ML backend optional.
    try:
        import yaml

        models_cfg = yaml.safe_load((settings.config_dir / "models.yaml").read_text()) or {}
        backend = models_cfg.get("embeddings", {}).get("backend", "hash")
        dim = int(models_cfg.get("embeddings", {}).get("dim", 384))
        model = models_cfg.get("embeddings", {}).get("model", "BAAI/bge-m3")
    except Exception:
        backend, dim, model = "hash", 384, "BAAI/bge-m3"

    if backend == "sentence_transformers":
        try:
            return SentenceTransformerEmbedder(model_name=model, dim=dim)
        except Exception:
            return HashEmbedder(dim=dim)
    return HashEmbedder(dim=dim)


def cosine(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    denom = (math.sqrt(float(np.dot(va, va))) * math.sqrt(float(np.dot(vb, vb)))) or 1.0
    return float(np.dot(va, vb) / denom)
