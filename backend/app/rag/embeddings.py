"""Local embeddings: Sentence Transformers with a deterministic offline fallback.

The production/primary backend is sentence-transformers/all-MiniLM-L6-v2.
`EMBEDDING_BACKEND=hash` provides a deterministic lexical embedding so the demo
and the test-suite remain runnable without downloading model weights.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading

import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)

DIMENSION = 384


class Embedder:
    kind = "base"
    dimension = DIMENSION

    def encode(self, texts: list[str]) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError

    @property
    def relevance_threshold(self) -> float:
        return settings.rag_relevance_threshold


class SentenceTransformerEmbedder(Embedder):
    kind = "sentence"

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        size = self.model.get_sentence_embedding_dimension()
        if size:
            self.dimension = int(size)
        logger.info("Loaded sentence-transformers model %s (dim=%s)", model_name, self.dimension)

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = self.model.encode(
            texts,
            batch_size=settings.embedding_batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float32)


class HashingEmbedder(Embedder):
    """Deterministic lexical hashing embedder (no external downloads)."""

    kind = "hash"
    dimension = DIMENSION
    _token_re = re.compile(r"[a-z0-9]+")

    def encode(self, texts: list[str]) -> np.ndarray:
        matrix = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row, text in enumerate(texts):
            tokens = self._token_re.findall((text or "").lower())
            if not tokens:
                continue
            for token in tokens:
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                value = int.from_bytes(digest, "big")
                index = value % self.dimension
                sign = 1.0 if (value >> 63) & 1 else -1.0
                matrix[row, index] += sign
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return matrix / norms

    @property
    def relevance_threshold(self) -> float:
        # Lexical similarity is far lower than dense sentence similarity; without
        # this floor, offline/test retrieval would reject every genuine match.
        return min(settings.rag_relevance_threshold, 0.05)


_embedder: Embedder | None = None
_embedder_lock = threading.Lock()


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is not None:
        return _embedder
    with _embedder_lock:
        if _embedder is not None:
            return _embedder
        backend = settings.embedding_backend
        if backend in {"auto", "sentence"}:
            try:
                _embedder = SentenceTransformerEmbedder(settings.embedding_model)
                return _embedder
            except Exception as exc:  # noqa: BLE001 - offline fallback is intentional
                if backend == "sentence":
                    raise
                logger.warning(
                    "Sentence Transformer unavailable (%s); using deterministic hash embedder. "
                    "Run with internet access once to cache the model for dense retrieval.",
                    exc,
                )
        _embedder = HashingEmbedder()
        return _embedder
