from __future__ import annotations

import logging
from threading import Lock
from typing import List, Optional


logger = logging.getLogger(__name__)


DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_DIM = 384


class EmbeddingDimensionMismatch(RuntimeError):
    pass


class EmbeddingService:

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        dimension: int = DEFAULT_DIM,
        device: Optional[str] = None,
    ):
        self.model_name = model_name
        self.dimension = dimension
        self.device = device
        self._model = None
        self._lock = Lock()


    def warmup(self) -> None:
        self._ensure_loaded()

    def embed_one(self, text: str) -> List[float]:
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        self._ensure_loaded()


        import numpy as np


        with self._lock:
            windows = [self._split_text_locked(text) for text in texts]
            flat = [part for group in windows for part in group]
            vectors = self._model.encode(
                flat,
                convert_to_numpy=True,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
        result = []
        offset = 0
        for group in windows:


            vector = np.mean(vectors[offset:offset + len(group)], axis=0)
            norm = np.linalg.norm(vector)
            result.append((vector / norm if norm else vector).tolist())
            offset += len(group)
        return result

    def split_text(self, text: str) -> list[str]:
        self._ensure_loaded()
        with self._lock:
            return self._split_text_locked(text)

    def _split_text_locked(self, text: str) -> list[str]:
        tokenizer = self._model.tokenizer
        budget = self._model.max_seq_length - tokenizer.num_special_tokens_to_add(False)
        if budget < 1:
            raise ValueError("Limite de tokens inválido no modelo de embeddings")
        offsets = tokenizer(text, add_special_tokens=False, truncation=False,
                            return_offsets_mapping=True)["offset_mapping"]
        if len(offsets) <= budget:
            return [text]
        parts = []
        stride = max(1, budget - min(20, budget // 5))
        for start in range(0, len(offsets), stride):
            end = min(start + budget, len(offsets))
            parts.append(text[offsets[start][0]:offsets[end - 1][1]])
            if end == len(offsets):
                break
        return parts

    def prepare_chunks(self, chunks: list[dict]) -> list[dict]:
        out = []
        for chunk in chunks:
            for part in self.split_text(chunk["text"]):
                out.append({**chunk, "text": part, "chunk_index": len(out)})
        return out


    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as e:
                raise RuntimeError(
                    "sentence-transformers não está instalado. "
                    "Rode: pip install sentence-transformers"
                ) from e

            self._model = SentenceTransformer(
                self.model_name,
                device=self.device,
            )
            actual_dim = self._model.get_sentence_embedding_dimension()
            if actual_dim != self.dimension:


                raise EmbeddingDimensionMismatch(
                    f"Modelo '{self.model_name}' produz embeddings de "
                    f"{actual_dim} dimensões, mas config/schema esperam "
                    f"{self.dimension}. Atualize config['embeddings']['dimension'] "
                    f"e o vector(N) em db/schema.sql para {actual_dim}, depois "
                    f"recarregue as fichas/orientações."
                )


__all__ = [
    "EmbeddingService",
    "EmbeddingDimensionMismatch",
    "DEFAULT_MODEL",
    "DEFAULT_DIM",
]
