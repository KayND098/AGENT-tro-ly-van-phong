"""
backend/tests/test_advanced_rag.py
Kiểm thử RAG nâng cao:
1. Semantic chunking theo tiêu đề mục, ranh giới câu & vùng chồng lấp (overlap)
2. LocalHashEmbeddingProvider (có dấu / không dấu, pack/unpack float32, cosine similarity)
3. GeminiEmbeddingProvider fallback an toàn khi lỗi API (không lộ key)
4. Hybrid Search (FTS5 + Vector + Reciprocal Rank Fusion) & lọc câu hỏi không liên quan
5. Chế độ vector-only, fts-only và get_rag_status()
6. Xóa tài liệu dọn sạch cả doc_chunk_vectors
"""
import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.app.rag.chunker import semantic_chunk_document
from backend.app.rag.embeddings import (
    GeminiEmbeddingProvider,
    LocalHashEmbeddingProvider,
    cosine_similarity,
    pack_vector,
    unpack_vector,
)
from backend.app.rag.retriever import FtsRetriever


def test_1_semantic_chunking_headings_and_overlap():
    long_sentences = " ".join(
        [f"Câu số {i} mô tả chi tiết quy trình phê duyệt nghỉ phép của nhân viên toàn thời gian." for i in range(1, 20)]
    )
    content = f"""# Sổ tay Nhân sự

## Quy trình nghỉ phép
{long_sentences}

## Quy định công tác phí
Nhân viên đi công tác được thanh toán vé máy bay và khách sạn theo hóa đơn hợp lệ.
"""
    chunks = semantic_chunk_document("so_tay.md", content, chunk_size=350, chunk_overlap=80)
    assert len(chunks) >= 3
    # Giữ đúng tên section
    sections = [c["section"] for c in chunks]
    assert "Quy trình nghỉ phép" in sections
    assert "Quy định công tác phí" in sections
    # Kiểm tra chunk_index tăng dần liên tục
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    # Kiểm tra overlap giữa 2 chunk đầu trong cùng mục nghỉ phép
    leave_chunks = [c["content"] for c in chunks if c["section"] == "Quy trình nghỉ phép"]
    assert len(leave_chunks) >= 2
    tail_words = leave_chunks[0].split()[-5:]
    assert any(w in leave_chunks[1] for w in tail_words)


def test_2_local_embeddings_vietnamese_and_binary_pack():
    provider = LocalHashEmbeddingProvider(dimension=256)
    v_acc, v_unacc, v_unrelated = provider.embed_texts([
        "Quy trình xin nghỉ phép năm và phê duyệt của quản lý",
        "quy trinh xin nghi phep nam va phe duyet cua quan ly",
        "Công thức nấu món phở bò tái lăn Hà Nội truyền thống",
    ])
    assert len(v_acc) == 256
    # Pack/unpack float32 giữ nguyên độ tương đồng
    restored = unpack_vector(pack_vector(v_acc))
    assert len(restored) == 256
    assert cosine_similarity(v_acc, restored) > 0.999
    # Bản có dấu và không dấu phải rất gần nhau
    sim_same = cosine_similarity(v_acc, v_unacc)
    sim_diff = cosine_similarity(v_acc, v_unrelated)
    assert sim_same > 0.65
    assert sim_same > sim_diff + 0.4


def test_3_gemini_embedding_fallback_sanitizes_key(caplog):
    fake_key = "AIzaSySecretKeyForUnitTest999"
    provider = GeminiEmbeddingProvider(api_key=fake_key, model="text-embedding-004")
    mock_client = MagicMock()
    mock_client.models.embed_content.side_effect = RuntimeError(f"403 Forbidden for key {fake_key}")
    provider._client = mock_client

    with caplog.at_level(logging.WARNING):
        vecs = provider.embed_texts(["quy định bảo mật thông tin"])

    assert len(vecs) == 1
    assert len(vecs[0]) == 256  # Fallback về LocalHashEmbeddingProvider
    assert fake_key not in caplog.text


def test_4_hybrid_search_rrf_and_unrelated_query(tmp_path: Path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "nghi_phep.md").write_text(
        "# Chính sách nghỉ phép\n\n## Thủ tục đăng ký\nNhân viên cần gửi đơn nghỉ phép trước 3 ngày làm việc qua hệ thống nội bộ.\n",
        encoding="utf-8",
    )
    (docs_dir / "bao_mat.md").write_text(
        "# Chính sách bảo mật\n\n## Mật khẩu\nTuyệt đối không chia sẻ mật khẩu hoặc API key ra ngoài công ty.\n",
        encoding="utf-8",
    )
    db_path = str(tmp_path / "rag_hybrid.db")
    retriever = FtsRetriever(
        db_path=db_path,
        docs_dir=str(docs_dir),
        auto_index=True,
        embedding_provider=LocalHashEmbeddingProvider(),
        search_mode="hybrid",
    )

    results = retriever.retrieve("thủ tục đăng ký nghỉ phép trước mấy ngày", top_k=3)
    assert len(results) >= 1
    assert results[0]["filename"] == "nghi_phep.md"
    assert results[0]["match_type"] in ("hybrid", "fts", "vector")

    # Câu hỏi hoàn toàn không liên quan trả về rỗng
    unrelated = retriever.retrieve("thời tiết sao hỏa hôm nay thế nào", top_k=3)
    assert unrelated == []


def test_5_vector_only_fts_only_and_rag_status(tmp_path: Path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "cong_tac.md").write_text(
        "# Công tác phí\n\n## Hạn mức lưu trú\nHạn mức khách sạn tối đa 1.500.000 VNĐ mỗi đêm khi đi công tác.\n",
        encoding="utf-8",
    )
    db_path = str(tmp_path / "rag_modes.db")

    vec_retriever = FtsRetriever(
        db_path=db_path,
        docs_dir=str(docs_dir),
        auto_index=True,
        embedding_provider=LocalHashEmbeddingProvider(),
        search_mode="vector",
    )
    status = vec_retriever.get_rag_status()
    assert status["search_mode"] == "vector"
    assert status["embedding_provider"] == "local"
    assert status["indexed_documents"] == 1
    assert status["indexed_chunks"] >= 1
    assert status["indexed_vectors"] == status["indexed_chunks"]

    vec_hits = vec_retriever.retrieve("han muc khach san cong tac", top_k=3)
    assert len(vec_hits) >= 1
    assert vec_hits[0]["filename"] == "cong_tac.md"
    assert vec_hits[0]["match_type"] == "vector"

    fts_retriever = FtsRetriever(
        db_path=db_path,
        docs_dir=str(docs_dir),
        auto_index=False,
        search_mode="fts",
    )
    fts_hits = fts_retriever.retrieve("khách sạn công tác", top_k=3)
    assert len(fts_hits) >= 1
    assert fts_hits[0]["filename"] == "cong_tac.md"


def test_6_delete_document_cleans_vectors(tmp_path: Path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "temp_policy.md").write_text(
        "## Quy định tạm\nTài liệu thử nghiệm để kiểm tra xóa vector.\n",
        encoding="utf-8",
    )
    db_path = str(tmp_path / "rag_del.db")
    retriever = FtsRetriever(
        db_path=db_path,
        docs_dir=str(docs_dir),
        auto_index=True,
        embedding_provider=LocalHashEmbeddingProvider(),
        search_mode="hybrid",
    )
    assert retriever.get_rag_status()["indexed_vectors"] >= 1

    assert retriever.delete_document("temp_policy.md") is True
    status_after = retriever.get_rag_status()
    assert status_after["indexed_documents"] == 0
    assert status_after["indexed_vectors"] == 0
