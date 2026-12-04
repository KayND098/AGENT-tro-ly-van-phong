import os
from pathlib import Path
from typing import Dict, Any
from .registry import registry, RiskLevel
from ..db import get_db_path
from ..rag.retriever import FtsRetriever, default_retriever


def _active_retriever() -> FtsRetriever:
    env_docs = os.environ.get("DOCS_DIR")
    if env_docs:
        target = Path(env_docs).resolve()
        if target != default_retriever.docs_dir:
            return FtsRetriever(db_path=get_db_path(), docs_dir=str(target), auto_index=True)
    return default_retriever


def search_documents_handler(query: str) -> Dict[str, Any]:
    """Tìm kiếm trong tài liệu nội bộ công ty qua FtsRetriever."""
    results = _active_retriever().retrieve(query=query, top_k=5)
    return {
        "query": query,
        "count": len(results),
        "documents": results,
    }

# Đăng ký tool search_documents mức READ
registry.register(
    name="search_documents",
    description="Tìm kiếm thông tin trong các tài liệu nội bộ của công ty (quy trình nghỉ phép, quy định công tác phí, báo cáo, chính sách bảo mật).",
    risk_level=RiskLevel.READ,
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Từ khóa tìm kiếm thông tin trong tài liệu nội bộ",
            }
        },
        "required": ["query"],
    },
    execute_fn=search_documents_handler,
)
