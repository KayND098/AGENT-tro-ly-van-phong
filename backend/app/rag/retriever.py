import os
import re
import hashlib
import sqlite3
import unicodedata
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from contextlib import contextmanager

from ..db import get_db_path, get_db
from .chunker import semantic_chunk_document
from .embeddings import (
    EmbeddingProvider,
    cosine_similarity,
    get_embedding_provider,
    pack_vector,
    unpack_vector,
)
from .extractor import (
    SUPPORTED_EXTENSIONS,
    DocumentValidationError,
    extract_text_from_bytes,
    extract_text_from_file,
    sanitize_filename,
    validate_file_bytes,
)

SAMPLE_DOC_FILENAMES = frozenset({
    "quy_trinh_nghi_phep.md",
    "quy_dinh_cong_tac_phi.md",
    "huong_dan_he_thong_bao_cao.md",
    "chinh_sach_bao_mat.md",
})

DEFAULT_DOCS_DIR = Path(
    os.environ.get("DOCS_DIR") or (Path(__file__).resolve().parent.parent.parent / "data" / "docs")
).resolve()

STOP_WORDS = {
    "tim", "tai", "lieu", "ve", "cua", "cho", "xem", "huong", "dan", "nhe", "a", "oi",
    "la", "va", "cac", "nhung", "trong", "khi", "duoc", "co", "nay", "do", "gi",
    "con", "cai", "duoi", "tren", "ngoai", "sao", "nao", "ai", "dau", "the", "giup",
    "len", "xuong", "ra", "vao",
    "tìm", "tài", "liệu", "về", "của", "cho", "xem", "hướng", "dẫn", "nhé", "ạ", "ơi",
    "là", "và", "các", "những", "trong", "khi", "được", "có", "này", "đó", "gì",
    "còn", "cái", "dưới", "trên", "ngoài", "sao", "nào", "ai", "đâu", "thế", "giúp",
    "lên", "xuống", "ra", "vào"
}

def remove_diacritics(text: str) -> str:
    """Loại bỏ dấu tiếng Việt để đối chiếu không dấu."""
    nfd = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return stripped.replace("đ", "d").replace("Đ", "D")

class Retriever(ABC):
    @abstractmethod
    def retrieve(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Tìm kiếm các tài liệu liên quan tới truy vấn."""
        pass

class FtsRetriever(Retriever):
    """
    Retriever sử dụng SQLite FTS5 với tokenizer unicode61 remove_diacritics 2.
    Hỗ trợ tìm kiếm tiếng Việt có dấu và không dấu, xếp hạng theo BM25 rank,
    lập chỉ mục tự động và ngăn chặn tấn công Path Traversal.
    """

    def __init__(
        self,
        db_path: Optional[str] = None,
        docs_dir: Optional[str] = None,
        auto_index: bool = True,
        embedding_provider: Optional[EmbeddingProvider] = None,
        search_mode: Optional[str] = None,
    ):
        self.db_path = db_path or get_db_path()
        self.docs_dir = Path(docs_dir or os.environ.get("DOCS_DIR") or DEFAULT_DOCS_DIR).resolve()
        self.has_fts5 = self._check_fts5_support()
        if not self.has_fts5:
            logging.warning("SQLite không hỗ trợ module FTS5 trên máy này. Tự động chuyển sang fallback keyword scoring.")

        raw_mode = (search_mode or os.environ.get("RAG_SEARCH_MODE") or "hybrid").strip().lower()
        self.search_mode = raw_mode if raw_mode in ("hybrid", "fts", "vector") else "hybrid"
        self.embedding_provider: Optional[EmbeddingProvider] = (
            embedding_provider if embedding_provider is not None else get_embedding_provider()
        )
        if self.embedding_provider is None and self.search_mode in ("hybrid", "vector"):
            self.search_mode = "fts"

        if auto_index:
            try:
                self.index_documents()
            except Exception as e:
                logging.warning("Không thể tự động lập chỉ mục khi khởi động (%s). Sẽ tiếp tục không crash.", str(e))

    @contextmanager
    def _get_connection(self):
        with get_db(self.db_path) as conn:
            yield conn

    def _check_fts5_support(self) -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_check USING fts5(x);")
                conn.execute("DROP TABLE IF EXISTS _fts5_check;")
            return True
        except Exception:
            return False

    def is_safe_file(self, filename: str) -> bool:
        """Kiểm tra chặn Path Traversal: Tuyệt đối không cho phép truy cập ngoài docs_dir."""
        if not filename or not isinstance(filename, str):
            return False
        # Chặn các ký tự điều hướng thư mục
        if ".." in filename or filename.startswith("/") or filename.startswith("\\") or ":" in filename:
            return False
        try:
            target = (self.docs_dir / filename).resolve()
            resolved_base = self.docs_dir.resolve()
            return target.is_relative_to(resolved_base) and target != resolved_base
        except Exception:
            return False

    def read_document(self, filename: str) -> str:
        """Đọc an toàn nội dung tài liệu (.md, .txt, .pdf, .docx) với cơ chế chặn Path Traversal."""
        if not self.is_safe_file(filename):
            raise ValueError(f"Đường dẫn tài liệu không hợp lệ hoặc vi phạm bảo mật: '{filename}'")
        target = (self.docs_dir / filename).resolve()
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Không tìm thấy tài liệu: '{filename}'")
        if target.suffix.lower() in (".pdf", ".docx"):
            return extract_text_from_file(target)
        return target.read_text(encoding="utf-8-sig")

    def chunk_document(self, filename: str, content: str) -> List[Dict[str, Any]]:
        """
        Phân đoạn tài liệu theo cấu trúc mục & ranh giới đoạn/câu có vùng chồng lấp (semantic chunking).
        Bảo toàn tên file, tiêu đề mục và thứ tự đoạn.
        """
        return semantic_chunk_document(filename=filename, content=content)

    def index_documents(self, force: bool = False) -> int:
        """
        Lập chỉ mục các tài liệu trong docs_dir vào SQLite FTS5.
        Chỉ nạp lại khi file thay đổi (so khớp mã băm sha256).
        Không crash nếu thư mục trống hoặc không tồn tại.
        """
        if not self.docs_dir.exists():
            os.makedirs(self.docs_dir, exist_ok=True)
            return 0

        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Tạo bảng quản lý phiên bản / mã băm tài liệu
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS doc_index_meta (
                    filename TEXT PRIMARY KEY,
                    file_hash TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)

            # Tạo bảng chỉ mục FTS5 hoặc bảng fallback
            if self.has_fts5:
                cursor.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks_fts USING fts5(
                        filename,
                        section,
                        content,
                        tokenize='unicode61 remove_diacritics 2'
                    );
                """)
            else:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS doc_chunks_fallback (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        filename TEXT NOT NULL,
                        section TEXT NOT NULL,
                        content TEXT NOT NULL
                    );
                """)

            # Bảng lưu vector embedding cho tìm kiếm ngữ nghĩa (Hybrid RAG)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS doc_chunk_vectors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    section TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL DEFAULT 0,
                    content TEXT NOT NULL,
                    embedding_provider TEXT NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    embedding BLOB NOT NULL
                );
            """)
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_doc_vectors_filename ON doc_chunk_vectors(filename);"
            )
            conn.commit()

            # Quét các file .md, .txt, .pdf, .docx trong docs_dir
            doc_files = [
                f for f in self.docs_dir.glob("*")
                if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
            ]
            existing_names = {f.name for f in doc_files}

            # Dọn chỉ mục cũ của các file đã bị xóa khỏi thư mục
            cursor.execute("SELECT filename FROM doc_index_meta")
            stale_names = [r["filename"] for r in cursor.fetchall() if r["filename"] not in existing_names]
            for stale in stale_names:
                if self.has_fts5:
                    cursor.execute("DELETE FROM doc_chunks_fts WHERE filename = ?", (stale,))
                else:
                    cursor.execute("DELETE FROM doc_chunks_fallback WHERE filename = ?", (stale,))
                cursor.execute("DELETE FROM doc_chunk_vectors WHERE filename = ?", (stale,))
                cursor.execute("DELETE FROM doc_index_meta WHERE filename = ?", (stale,))

            indexed_count = 0

            for doc_file in doc_files:
                filename = doc_file.name
                if not self.is_safe_file(filename):
                    continue

                try:
                    file_bytes = doc_file.read_bytes()
                    file_hash = hashlib.sha256(file_bytes).hexdigest()
                except Exception as e:
                    logging.warning("Không thể đọc file '%s' khi lập chỉ mục: %s", filename, str(e))
                    continue

                # Kiểm tra mã băm xem file có thay đổi hay không (và đã có vector đúng provider chưa)
                if not force:
                    cursor.execute("SELECT file_hash FROM doc_index_meta WHERE filename = ?", (filename,))
                    row = cursor.fetchone()
                    if row and row["file_hash"] == file_hash:
                        if self.embedding_provider is None:
                            continue
                        vec_row = cursor.execute(
                            "SELECT embedding_provider FROM doc_chunk_vectors WHERE filename = ? LIMIT 1",
                            (filename,),
                        ).fetchone()
                        if vec_row and vec_row["embedding_provider"] == self.embedding_provider.name:
                            continue

                # Trích xuất nội dung văn bản (hỗ trợ .md, .txt, .pdf, .docx) và phân đoạn
                try:
                    text_content = extract_text_from_bytes(filename, file_bytes)
                except Exception as e:
                    logging.warning("Không thể trích xuất văn bản từ '%s': %s", filename, str(e))
                    continue

                chunks = self.chunk_document(filename, text_content)

                # Xóa dữ liệu cũ của file
                if self.has_fts5:
                    cursor.execute("DELETE FROM doc_chunks_fts WHERE filename = ?", (filename,))
                    for c in chunks:
                        cursor.execute(
                            "INSERT INTO doc_chunks_fts (filename, section, content) VALUES (?, ?, ?)",
                            (c["filename"], c["section"], c["content"]),
                        )
                else:
                    cursor.execute("DELETE FROM doc_chunks_fallback WHERE filename = ?", (filename,))
                    for c in chunks:
                        cursor.execute(
                            "INSERT INTO doc_chunks_fallback (filename, section, content) VALUES (?, ?, ?)",
                            (c["filename"], c["section"], c["content"]),
                        )

                # Tạo và lưu vector embeddings vào SQLite
                cursor.execute("DELETE FROM doc_chunk_vectors WHERE filename = ?", (filename,))
                if self.embedding_provider is not None and chunks:
                    try:
                        texts_to_embed = [f"{c['section']}\n{c['content']}" for c in chunks]
                        vectors = self.embedding_provider.embed_texts(texts_to_embed)
                        for idx, (c, vec) in enumerate(zip(chunks, vectors)):
                            if not vec:
                                continue
                            cursor.execute(
                                """
                                INSERT INTO doc_chunk_vectors
                                    (filename, section, chunk_index, content, embedding_provider, embedding_dim, embedding)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    c["filename"],
                                    c["section"],
                                    int(c.get("chunk_index", idx)),
                                    c["content"],
                                    self.embedding_provider.name,
                                    len(vec),
                                    pack_vector(vec),
                                ),
                            )
                    except Exception as e:
                        logging.warning("Không thể tạo vector embedding cho '%s': %s", filename, str(e))

                now_iso = datetime.now(timezone.utc).isoformat()
                cursor.execute("""
                    INSERT INTO doc_index_meta (filename, file_hash, chunk_count, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(filename) DO UPDATE SET
                        file_hash = excluded.file_hash,
                        chunk_count = excluded.chunk_count,
                        updated_at = excluded.updated_at;
                """, (filename, file_hash, len(chunks), now_iso))

                indexed_count += len(chunks)

            conn.commit()
            return indexed_count

    def list_documents(self) -> List[Dict[str, Any]]:
        """Liệt kê tất cả tài liệu hợp lệ trong docs_dir kèm metadata chỉ mục."""
        if not self.docs_dir.exists():
            return []
        self.index_documents(force=False)
        meta_map: Dict[str, Dict[str, Any]] = {}
        try:
            with self._get_connection() as conn:
                rows = conn.execute("SELECT filename, chunk_count, updated_at FROM doc_index_meta").fetchall()
                for r in rows:
                    meta_map[r["filename"]] = {"chunk_count": r["chunk_count"], "updated_at": r["updated_at"]}
        except Exception:
            pass

        items: List[Dict[str, Any]] = []
        for f in sorted(self.docs_dir.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
            if not f.is_file() or f.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            if not self.is_safe_file(f.name):
                continue
            stat = f.stat()
            meta = meta_map.get(f.name, {})
            items.append({
                "filename": f.name,
                "extension": f.suffix.lower().lstrip("."),
                "size_bytes": stat.st_size,
                "chunk_count": int(meta.get("chunk_count", 0)),
                "updated_at": meta.get("updated_at") or datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "is_sample": f.name in SAMPLE_DOC_FILENAMES,
            })
        return items

    def save_uploaded_document(self, raw_filename: str, data: bytes) -> Dict[str, Any]:
        """
        Kiểm định, trích xuất thử văn bản, lưu file an toàn vào docs_dir và lập chỉ mục ngay lập tức.
        """
        clean_name, ext = validate_file_bytes(raw_filename, data)
        if not self.is_safe_file(clean_name):
            raise DocumentValidationError(f"Tên tệp '{raw_filename}' vi phạm bảo mật đường dẫn.")

        extracted_text = extract_text_from_bytes(clean_name, data)
        if not extracted_text or not extracted_text.strip():
            raise DocumentValidationError(
                "Không trích xuất được nội dung văn bản từ tệp này "
                "(nếu là PDF scan ảnh hoặc tệp phức tạp, hãy cài pypdf trong requirements.txt hoặc dùng bản có lớp văn bản)."
            )

        os.makedirs(self.docs_dir, exist_ok=True)
        target = (self.docs_dir / clean_name).resolve()
        if not target.is_relative_to(self.docs_dir.resolve()):
            raise DocumentValidationError("Đường dẫn lưu tệp không hợp lệ.")

        target.write_bytes(data)
        self.index_documents(force=False)

        chunk_count = 0
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT chunk_count, updated_at FROM doc_index_meta WHERE filename = ?",
                (clean_name,),
            ).fetchone()
            if row:
                chunk_count = int(row["chunk_count"])
                updated_at = row["updated_at"]

        return {
            "filename": clean_name,
            "extension": ext.lstrip("."),
            "size_bytes": len(data),
            "chunk_count": chunk_count,
            "updated_at": updated_at,
            "is_sample": clean_name in SAMPLE_DOC_FILENAMES,
        }

    def delete_document(self, filename: str) -> bool:
        """Xóa tệp khỏi docs_dir và gỡ sạch chỉ mục FTS5/meta tương ứng."""
        if not self.is_safe_file(filename):
            raise DocumentValidationError(f"Đường dẫn tài liệu không hợp lệ: '{filename}'")
        target = (self.docs_dir / filename).resolve()
        if not target.exists() or not target.is_file():
            return False

        target.unlink()
        with self._get_connection() as conn:
            if self.has_fts5:
                conn.execute("DELETE FROM doc_chunks_fts WHERE filename = ?", (filename,))
            else:
                conn.execute("DELETE FROM doc_chunks_fallback WHERE filename = ?", (filename,))
            conn.execute("DELETE FROM doc_chunk_vectors WHERE filename = ?", (filename,))
            conn.execute("DELETE FROM doc_index_meta WHERE filename = ?", (filename,))
            conn.commit()
        return True

    def get_rag_status(self) -> Dict[str, Any]:
        """Trả về thông tin cấu hình và trạng thái chỉ mục RAG hiện tại."""
        indexed_docs = 0
        indexed_chunks = 0
        indexed_vectors = 0
        try:
            with self._get_connection() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS doc_cnt, COALESCE(SUM(chunk_count), 0) AS chunk_cnt FROM doc_index_meta"
                ).fetchone()
                if row:
                    indexed_docs = int(row["doc_cnt"])
                    indexed_chunks = int(row["chunk_cnt"])
                vrow = conn.execute("SELECT COUNT(*) AS vec_cnt FROM doc_chunk_vectors").fetchone()
                if vrow:
                    indexed_vectors = int(vrow["vec_cnt"])
        except Exception:
            pass

        return {
            "search_mode": self.search_mode,
            "embedding_provider": self.embedding_provider.name if self.embedding_provider else "none",
            "embedding_dim": self.embedding_provider.dimension if self.embedding_provider else 0,
            "has_fts5": self.has_fts5,
            "indexed_documents": indexed_docs,
            "indexed_chunks": indexed_chunks,
            "indexed_vectors": indexed_vectors,
        }

    def _retrieve_vector(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Tìm kiếm ngữ nghĩa bằng độ tương đồng cosine trên bảng doc_chunk_vectors."""
        if self.embedding_provider is None:
            return []
        try:
            query_vec = self.embedding_provider.embed_query(query)
            if not query_vec:
                return []
            with self._get_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT filename, section, content, embedding, embedding_dim
                    FROM doc_chunk_vectors
                    WHERE embedding_provider = ?
                    """,
                    (self.embedding_provider.name,),
                ).fetchall()
        except Exception as exc:
            logging.warning("Lỗi truy vấn vector embedding: %s", str(exc))
            return []

        if not rows:
            return []

        threshold = float(getattr(self.embedding_provider, "min_similarity", 0.22))
        scored: List[Dict[str, Any]] = []
        for r in rows:
            if int(r["embedding_dim"]) != len(query_vec):
                continue
            vec = unpack_vector(r["embedding"])
            sim = cosine_similarity(query_vec, vec)
            if sim >= threshold:
                scored.append({
                    "filename": r["filename"],
                    "section": r["section"],
                    "content": r["content"],
                    "score": round(sim, 4),
                    "match_type": "vector",
                })

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    @staticmethod
    def _fuse_rrf(
        fts_results: List[Dict[str, Any]],
        vec_results: List[Dict[str, Any]],
        top_k: int = 5,
        rrf_k: int = 60,
        w_fts: float = 0.55,
        w_vec: float = 0.45,
    ) -> List[Dict[str, Any]]:
        """Kết hợp kết quả FTS5 và Vector bằng Reciprocal Rank Fusion (RRF)."""
        fused: Dict[tuple, Dict[str, Any]] = {}

        for rank, item in enumerate(fts_results, start=1):
            key = (item["filename"], item["section"], item["content"])
            entry = fused.setdefault(
                key,
                {
                    "filename": item["filename"],
                    "section": item["section"],
                    "content": item["content"],
                    "score": 0.0,
                    "has_fts": False,
                    "has_vec": False,
                },
            )
            entry["score"] += w_fts / (rrf_k + rank)
            entry["has_fts"] = True

        for rank, item in enumerate(vec_results, start=1):
            key = (item["filename"], item["section"], item["content"])
            entry = fused.setdefault(
                key,
                {
                    "filename": item["filename"],
                    "section": item["section"],
                    "content": item["content"],
                    "score": 0.0,
                    "has_fts": False,
                    "has_vec": False,
                },
            )
            entry["score"] += w_vec / (rrf_k + rank)
            entry["has_vec"] = True

        ranked = sorted(fused.values(), key=lambda x: x["score"], reverse=True)[:top_k]
        return [
            {
                "filename": r["filename"],
                "section": r["section"],
                "content": r["content"],
                "score": round(r["score"], 6),
                "match_type": (
                    "hybrid" if (r["has_fts"] and r["has_vec"])
                    else ("fts" if r["has_fts"] else "vector")
                ),
            }
            for r in ranked
        ]

    def _retrieve_fts(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Tìm kiếm từ khóa (FTS5 BM25 hoặc fallback keyword scoring)."""
        if not query or not query.strip():
            return []

        clean_query = query.strip()
        # Tách các từ khóa hợp lệ
        raw_terms = re.findall(r"[\w]+", clean_query)
        if not raw_terms:
            return []

        # Lọc bỏ stop words phổ biến nếu còn từ khóa chính
        meaningful_terms = [t for t in raw_terms if len(t) > 1 and t.lower() not in STOP_WORDS]
        terms = meaningful_terms if meaningful_terms else raw_terms

        # Chuẩn hóa term thành chữ cái/chữ số
        clean_terms = [re.sub(r"[^A-Za-z0-9À-ỹ]", "", t) for t in terms if t]
        clean_terms = [t for t in clean_terms if t]
        if not clean_terms:
            return []

        # 1. Truy vấn bằng FTS5 (nếu hỗ trợ)
        if self.has_fts5:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()

                    # Chiến lược 1: Thử truy vấn AND (tất cả các từ khóa đều xuất hiện trong chunk)
                    # Ưu tiên độ chính xác cao nhất
                    if len(clean_terms) >= 2:
                        fts_and_query = " AND ".join(f'"{t}"' for t in clean_terms)
                        cursor.execute("""
                            SELECT filename, section, content, rank
                            FROM doc_chunks_fts
                            WHERE doc_chunks_fts MATCH ?
                            ORDER BY rank
                            LIMIT ?
                        """, (fts_and_query, top_k))
                        rows = cursor.fetchall()
                        if rows:
                            return [
                                {
                                    "filename": r["filename"],
                                    "section": r["section"],
                                    "content": r["content"],
                                    "score": round(abs(float(r["rank"])), 4),
                                }
                                for r in rows
                            ]

                    # Chiến lược 2: Nếu AND không có kết quả (ví dụ query dài có thêm từ bổ nghĩa),
                    # dùng truy vấn OR nhưng yêu cầu khớp tối thiểu một ngưỡng từ khóa cần thiết
                    fts_or_query = " OR ".join(f'"{t}"' for t in clean_terms)
                    cursor.execute("""
                        SELECT filename, section, content, rank
                        FROM doc_chunks_fts
                        WHERE doc_chunks_fts MATCH ?
                        ORDER BY rank
                        LIMIT ?
                    """, (fts_or_query, top_k * 2))
                    candidate_rows = cursor.fetchall()

                    # Lọc ứng viên: phải chứa tỷ lệ từ khóa đủ cao để tránh khớp bừa bãi âm tiết ngẫu nhiên
                    if len(clean_terms) <= 2:
                        min_match = len(clean_terms)
                    elif len(clean_terms) <= 4:
                        min_match = len(clean_terms) - 1
                    else:
                        min_match = max(3, int(len(clean_terms) * 0.7))

                    filtered_results = []

                    for r in candidate_rows:
                        content_lower = r["content"].lower()
                        content_unacc = remove_diacritics(content_lower)
                        matched_words = 0
                        for t in clean_terms:
                            t_lower = t.lower()
                            t_unacc = remove_diacritics(t_lower)
                            # Khớp nguyên từ để tránh khớp phụ âm rời
                            if re.search(rf"\b{re.escape(t_lower)}\b", content_lower) or re.search(rf"\b{re.escape(t_unacc)}\b", content_unacc):
                                matched_words += 1

                        if matched_words >= min_match:
                            filtered_results.append({
                                "filename": r["filename"],
                                "section": r["section"],
                                "content": r["content"],
                                "score": round(abs(float(r["rank"])), 4),
                            })
                            if len(filtered_results) >= top_k:
                                break

                    if filtered_results:
                        return filtered_results

            except Exception as e:
                logging.warning("Lỗi truy vấn FTS5 (%s). Chuyển sang fallback keyword matching.", str(e))

        # 2. Phương án Fallback bằng Python keyword scoring (không cần FTS5)
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                if self.has_fts5:
                    cursor.execute("SELECT filename, section, content FROM doc_chunks_fts")
                else:
                    cursor.execute("SELECT filename, section, content FROM doc_chunks_fallback")
                rows = cursor.fetchall()

            scored_chunks = []
            if len(clean_terms) <= 2:
                min_match = len(clean_terms)
            elif len(clean_terms) <= 4:
                min_match = len(clean_terms) - 1
            else:
                min_match = max(3, int(len(clean_terms) * 0.7))

            for r in rows:
                content_lower = r["content"].lower()
                content_unaccented = remove_diacritics(content_lower)
                matched_count = 0
                score = 0.0

                for t in clean_terms:
                    t_lower = t.lower()
                    t_unaccented = remove_diacritics(t_lower)
                    if t_lower in content_lower:
                        score += 2.0
                        matched_count += 1
                    elif t_unaccented in content_unaccented:
                        score += 1.0
                        matched_count += 1

                if matched_count >= min_match and score > 0:
                    scored_chunks.append({
                        "filename": r["filename"],
                        "section": r["section"],
                        "content": r["content"],
                        "score": round(score, 4),
                    })

            scored_chunks.sort(key=lambda x: x["score"], reverse=True)
            return scored_chunks[:top_k]
        except Exception as e:
            logging.error("Lỗi trong fallback keyword retriever: %s", str(e))
            return []

    def retrieve(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Tìm kiếm các đoạn tài liệu phù hợp nhất với truy vấn.
        Hỗ trợ 3 chế độ (RAG_SEARCH_MODE):
        - hybrid (mặc định): Kết hợp FTS5 (từ khóa) + Vector Cosine (ngữ nghĩa) bằng RRF.
        - fts: Chỉ tìm kiếm từ khóa FTS5 / fallback.
        - vector: Chỉ tìm kiếm vector embedding.
        Câu hỏi hoàn toàn không liên quan sẽ trả về danh sách rỗng.
        """
        if not query or not query.strip():
            return []

        if self.search_mode == "fts" or self.embedding_provider is None:
            return self._retrieve_fts(query, top_k=top_k)

        if self.search_mode == "vector":
            return self._retrieve_vector(query, top_k=top_k)

        # Chế độ hybrid: kết hợp FTS5 và Vector bằng Reciprocal Rank Fusion (RRF)
        candidate_k = max(top_k * 2, 8)
        fts_results = self._retrieve_fts(query, top_k=candidate_k)
        vec_results = self._retrieve_vector(query, top_k=candidate_k)

        if not fts_results and not vec_results:
            return []
        if not vec_results:
            return fts_results[:top_k]
        if not fts_results:
            return vec_results[:top_k]

        return self._fuse_rrf(fts_results, vec_results, top_k=top_k)

# Khởi tạo instance retriever mặc định
default_retriever = FtsRetriever()
