"""
backend/app/documents_router.py
API quản lý kho tài liệu nội bộ (RAG):
- GET  /documents                   : Liệt kê tài liệu đã lập chỉ mục
- POST /documents/upload            : Tải lên (.md, .txt, .pdf, .docx), kiểm định an toàn & lập chỉ mục ngay
- GET  /documents/{filename}/preview: Xem trước nội dung văn bản đã trích xuất
- DELETE /documents/{filename}      : Xóa tài liệu khỏi ổ đĩa & chỉ mục FTS5
- POST /documents/reindex           : Lập chỉ mục lại toàn bộ kho tài liệu
Mọi thao tác ghi đều kiểm tra CSRF, đăng nhập (require_user) và ghi audit_log.
"""
import base64
import binascii
import os
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .auth.router import _check_csrf, require_user
from .db import get_db_path, record_audit_log
from .rag.extractor import MAX_FILE_SIZE_BYTES, SUPPORTED_EXTENSIONS, DocumentValidationError
from .rag.retriever import FtsRetriever, default_retriever

router = APIRouter(prefix="/documents", tags=["documents"])

# Base64 phình ~33%; chặn sớm chuỗi vượt quá ngưỡng an toàn trước khi giải mã
_MAX_BASE64_LEN = int(MAX_FILE_SIZE_BYTES * 4 / 3) + 1024
_PREVIEW_CHAR_LIMIT = 5000


class UploadDocumentRequest(BaseModel):
    filename: str = Field(..., description="Tên tệp gốc kèm phần mở rộng (.md, .txt, .pdf, .docx)")
    content_base64: str = Field(..., description="Nội dung tệp mã hóa Base64")


def _extract_user_id(user: Any) -> Optional[int]:
    if isinstance(user, dict):
        return user.get("id")
    return getattr(user, "id", None)


def get_documents_retriever() -> FtsRetriever:
    """
    Trả về retriever phù hợp với cấu hình môi trường hiện tại.
    Nếu DOCS_DIR hoặc DATABASE_PATH khớp default_retriever thì dùng trực tiếp default_retriever;
    nếu thay đổi (ví dụ trong môi trường test cô lập) thì tạo FtsRetriever trỏ đúng đường dẫn đó.
    """
    env_docs = os.environ.get("DOCS_DIR")
    env_db = get_db_path()
    target_docs = Path(env_docs).resolve() if env_docs else default_retriever.docs_dir
    if target_docs == default_retriever.docs_dir and env_db == default_retriever.db_path:
        return default_retriever
    return FtsRetriever(db_path=env_db, docs_dir=str(target_docs), auto_index=True)


@router.get("")
def list_documents(_user=Depends(require_user)) -> Dict[str, Any]:
    retriever = get_documents_retriever()
    return {
        "documents": retriever.list_documents(),
        "supported_extensions": sorted(SUPPORTED_EXTENSIONS),
        "max_size_mb": MAX_FILE_SIZE_BYTES // (1024 * 1024),
        "rag": retriever.get_rag_status(),
    }


@router.post("/upload")
def upload_document(
    payload: UploadDocumentRequest,
    _user=Depends(require_user),
    req: Request = None,
) -> Dict[str, Any]:
    if req is not None:
        _check_csrf(req)

    raw_b64 = (payload.content_base64 or "").strip()
    # Hỗ trợ bỏ tiền tố data URL (data:...;base64,...) nếu client gửi kèm
    if "," in raw_b64[:120] and raw_b64[:40].lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1].strip()

    if not raw_b64:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nội dung tệp tải lên trống.")
    if len(raw_b64) > _MAX_BASE64_LEN:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Tệp vượt quá dung lượng tối đa {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
        )

    try:
        file_bytes = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dữ liệu mã hóa Base64 không hợp lệ.")

    retriever = get_documents_retriever()
    try:
        doc_meta = retriever.save_uploaded_document(payload.filename, file_bytes)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    user_id = _extract_user_id(_user)
    record_audit_log(
        action_type="DOCUMENT_UPLOADED",
        tool_name="upload_document",
        original_args={"filename": doc_meta["filename"], "size_bytes": doc_meta["size_bytes"]},
        result={"chunk_count": doc_meta["chunk_count"]},
        status="SUCCESS",
        user_id=user_id,
    )
    return {"success": True, "document": doc_meta}


@router.get("/{filename}/preview")
def preview_document(filename: str, _user=Depends(require_user)) -> Dict[str, Any]:
    retriever = get_documents_retriever()
    try:
        full_text = retriever.read_document(filename)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    truncated = len(full_text) > _PREVIEW_CHAR_LIMIT
    content = full_text[:_PREVIEW_CHAR_LIMIT] + ("\n\n… (đã rút gọn bản xem trước)" if truncated else "")
    return {
        "filename": filename,
        "content": content,
        "total_chars": len(full_text),
        "truncated": truncated,
    }


@router.delete("/{filename}")
def delete_document(
    filename: str,
    _user=Depends(require_user),
    req: Request = None,
) -> Dict[str, Any]:
    if req is not None:
        _check_csrf(req)

    retriever = get_documents_retriever()
    try:
        deleted = retriever.delete_document(filename)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy tài liệu '{filename}'.")

    user_id = _extract_user_id(_user)
    record_audit_log(
        action_type="DOCUMENT_DELETED",
        tool_name="delete_document",
        original_args={"filename": filename},
        result={"deleted": True},
        status="SUCCESS",
        user_id=user_id,
    )
    return {"success": True, "filename": filename}


@router.post("/reindex")
def reindex_documents(_user=Depends(require_user), req: Request = None) -> Dict[str, Any]:
    if req is not None:
        _check_csrf(req)
    retriever = get_documents_retriever()
    indexed_chunks = retriever.index_documents(force=True)
    return {
        "success": True,
        "indexed_chunks": indexed_chunks,
        "documents": retriever.list_documents(),
        "rag": retriever.get_rag_status(),
    }
