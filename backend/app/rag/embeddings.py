"""
backend/app/rag/embeddings.py
Cung cấp Vector Embeddings cho RAG nâng cao:
- LocalHashEmbeddingProvider (mặc định): Hoàn toàn cục bộ, không cần mạng hay API key,
  kết hợp word unigram, word bigram và character 3-gram (có dấu + không dấu tiếng Việt)
  băm về vector 256 chiều chuẩn hóa L2.
- GeminiEmbeddingProvider (tùy chọn khi RAG_EMBEDDING_PROVIDER=gemini và có GEMINI_API_KEY):
  Gọi Google GenAI Embeddings API, tự động che giấu API key trong log và fallback an toàn
  về LocalHashEmbeddingProvider nếu gặp lỗi mạng/quota.
"""
import hashlib
import logging
import math
import os
import re
import struct
import unicodedata
from abc import ABC, abstractmethod
from typing import List, Optional, Sequence

DEFAULT_LOCAL_DIM = 256
DEFAULT_GEMINI_EMBED_MODEL = "text-embedding-004"

_TOKEN_RE = re.compile(r"[A-Za-z0-9À-ỹ]+")


def _strip_diacritics(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return stripped.replace("đ", "d").replace("Đ", "D")


def pack_vector(vec: Sequence[float]) -> bytes:
    """Đóng gói vector float32 thành BLOB gọn nhẹ để lưu trong SQLite."""
    if not vec:
        return b""
    return struct.pack(f"<{len(vec)}f", *vec)


def unpack_vector(blob: bytes) -> List[float]:
    """Giải mã BLOB float32 từ SQLite thành danh sách float."""
    if not blob:
        return []
    count = len(blob) // 4
    if count == 0:
        return []
    return list(struct.unpack(f"<{count}f", blob[: count * 4]))


def l2_normalize(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Tính độ tương đồng cosine giữa 2 vector cùng chiều."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    return dot / math.sqrt(norm_a * norm_b)


class EmbeddingProvider(ABC):
    name: str = "base"
    dimension: int = DEFAULT_LOCAL_DIM
    min_similarity: float = 0.22

    @abstractmethod
    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Tạo danh sách vector cho các đoạn văn bản."""
        pass

    def embed_query(self, text: str) -> List[float]:
        """Tạo vector cho câu truy vấn."""
        vecs = self.embed_texts([text])
        return vecs[0] if vecs else [0.0] * self.dimension


class LocalHashEmbeddingProvider(EmbeddingProvider):
    """
    Embedding cục bộ nhẹ, nhanh, tất định (deterministic):
    - Trích xuất word unigram, word bigram và character 3-gram cho cả bản có dấu & không dấu.
    - Dùng signed feature hashing (blake2b) vào không gian vector `dimension` chiều + chuẩn hóa L2.
    """

    def __init__(self, dimension: int = DEFAULT_LOCAL_DIM):
        self.name = "local"
        self.dimension = max(64, int(dimension))
        self.min_similarity = 0.22

    def _add_feature(self, vec: List[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest[:4], "little")
        idx = val % self.dimension
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    def _embed_single(self, text: str) -> List[float]:
        vec = [0.0] * self.dimension
        if not text or not text.strip():
            return vec

        lower = text.lower()
        unacc = _strip_diacritics(lower)

        tokens_orig = _TOKEN_RE.findall(lower)
        tokens_unacc = _TOKEN_RE.findall(unacc)

        # 1. Word unigrams (có dấu + không dấu)
        for tok in tokens_orig:
            if len(tok) >= 2:
                self._add_feature(vec, f"w:{tok}", 2.0)
        for tok in tokens_unacc:
            if len(tok) >= 2:
                self._add_feature(vec, f"wu:{tok}", 1.8)

        # 2. Word bigrams (giữ cụm từ như "nghi phep", "cong tac phi")
        for i in range(len(tokens_unacc) - 1):
            bg = f"{tokens_unacc[i]}_{tokens_unacc[i + 1]}"
            self._add_feature(vec, f"bg:{bg}", 2.4)

        # 3. Character 3-grams trên bản không dấu (tăng khả năng khớp biến thể từ)
        compact = " ".join(tokens_unacc)
        if len(compact) >= 3:
            for i in range(len(compact) - 2):
                gram = compact[i : i + 3]
                if " " not in gram:
                    self._add_feature(vec, f"c3:{gram}", 0.5)

        return l2_normalize(vec)

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_single(t) for t in texts]


class GeminiEmbeddingProvider(EmbeddingProvider):
    """
    Embedding thật qua Google GenAI SDK (`google-genai`).
    Tự động fallback về LocalHashEmbeddingProvider nếu API lỗi hoặc không khả dụng.
    """

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_EMBED_MODEL,
        fallback: Optional[EmbeddingProvider] = None,
    ):
        self.name = f"gemini:{model}"
        self.model = model
        self._api_key = api_key
        self._fallback = fallback or LocalHashEmbeddingProvider()
        self.dimension = 768
        self.min_similarity = 0.45
        self._client = None

    def _get_client(self):
        if self._client is None:
            from google import genai
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _sanitize_err(self, msg: str) -> str:
        if self._api_key and self._api_key in msg:
            return msg.replace(self._api_key, "***")
        return msg

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        try:
            client = self._get_client()
            resp = client.models.embed_content(model=self.model, contents=texts)
            embeddings = getattr(resp, "embeddings", None) or []
            vectors: List[List[float]] = []
            for emb in embeddings:
                values = list(getattr(emb, "values", None) or [])
                if values:
                    self.dimension = len(values)
                    vectors.append(l2_normalize(values))
            if len(vectors) == len(texts):
                return vectors
            raise RuntimeError("Số lượng vector trả về không khớp số đoạn văn bản.")
        except Exception as exc:
            logging.warning(
                "GeminiEmbeddingProvider lỗi (%s). Fallback sang LocalHashEmbeddingProvider.",
                self._sanitize_err(str(exc)),
            )
            return self._fallback.embed_texts(texts)


def get_embedding_provider() -> Optional[EmbeddingProvider]:
    """
    Factory chọn EmbeddingProvider từ biến môi trường:
    - RAG_EMBEDDING_PROVIDER=local (mặc định): LocalHashEmbeddingProvider
    - RAG_EMBEDDING_PROVIDER=gemini: GeminiEmbeddingProvider (fallback local nếu thiếu GEMINI_API_KEY)
    - RAG_EMBEDDING_PROVIDER=none / off: Tắt vector embedding (chỉ dùng FTS5)
    """
    provider_name = (os.environ.get("RAG_EMBEDDING_PROVIDER") or "local").strip().lower()
    if provider_name in ("none", "off", "disabled", "fts"):
        return None
    if provider_name == "gemini":
        api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        model = (os.environ.get("RAG_EMBEDDING_MODEL") or DEFAULT_GEMINI_EMBED_MODEL).strip()
        if not api_key or api_key == "your_key_here":
            logging.warning(
                "RAG_EMBEDDING_PROVIDER=gemini nhưng thiếu GEMINI_API_KEY. Dùng LocalHashEmbeddingProvider."
            )
            return LocalHashEmbeddingProvider()
        return GeminiEmbeddingProvider(api_key=api_key, model=model)
    return LocalHashEmbeddingProvider()
