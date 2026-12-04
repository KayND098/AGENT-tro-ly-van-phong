"""
backend/app/tools/drive.py
Tool tìm kiếm file trên Google Drive (bao gồm cả Shared with me) - mức rủi ro READ.
"""
import os
from typing import Any, Dict, List, Optional

from ..auth.config import DRIVE_METADATA_SCOPE, DRIVE_READONLY_SCOPE, is_demo_mode
from ..auth.db_auth import get_user_google_token
from .registry import RiskLevel, registry


class MockDriveProvider:
    def __init__(self):
        self.files = [
            {
                "id": "mock-sheet-khach-hang-001",
                "name": "Khách hàng",
                "mime_type": "application/vnd.google-apps.spreadsheet",
                "web_view_link": "https://docs.google.com/spreadsheets/d/mock-sheet-khach-hang-001/edit",
                "modified_time": "2026-12-04T08:00:00Z",
                "shared": True,
                "owners": ["demo@example.com"],
            },
            {
                "id": "mock-sheet-bao-cao-q4-002",
                "name": "Báo cáo doanh thu Q4",
                "mime_type": "application/vnd.google-apps.spreadsheet",
                "web_view_link": "https://docs.google.com/spreadsheets/d/mock-sheet-bao-cao-q4-002/edit",
                "modified_time": "2026-12-03T10:30:00Z",
                "shared": False,
                "owners": ["demo@example.com"],
            },
        ]

    def search_files(
        self,
        query: str,
        file_type: Optional[str] = None,
        shared_with_me: bool = False,
        max_results: int = 10,
    ) -> List[Dict[str, Any]]:
        q_lower = (query or "").strip().lower()
        out = []
        for f in self.files:
            if shared_with_me and not f["shared"]:
                continue
            if q_lower and q_lower not in f["name"].lower():
                continue
            out.append(f)
        return out[:max_results]


mock_drive_provider = MockDriveProvider()


def _use_google_drive() -> bool:
    if is_demo_mode():
        return False
    mode = os.getenv("DRIVE_PROVIDER", os.getenv("SHEETS_PROVIDER", "mock")).strip().lower()
    return mode == "google"


def search_drive_files_handler(
    query: str,
    file_type: Optional[str] = None,
    shared_with_me: bool = False,
    max_results: int = 10,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Tìm file trên Google Drive theo tên (hỗ trợ cả Shared with me) để lấy file ID / spreadsheet_id."""
    if not _use_google_drive():
        files = mock_drive_provider.search_files(
            query=query,
            file_type=file_type,
            shared_with_me=shared_with_me,
            max_results=max_results,
        )
        return {"provider": "mock", "query": query, "count": len(files), "files": files}

    user_id = user.get("id") if isinstance(user, dict) else getattr(user, "id", None)
    if not user_id:
        return {
            "error": "drive_not_connected",
            "message": "Vui lòng đăng nhập và kết nối Google Drive trong mục Cài đặt.",
        }

    token_row = get_user_google_token(user_id)
    granted = set((token_row.get("scopes") or "").split()) if token_row else set()
    if not token_row or (DRIVE_READONLY_SCOPE not in granted and DRIVE_METADATA_SCOPE not in granted):
        return {
            "error": "drive_not_connected",
            "message": "Tài khoản của bạn chưa cấp quyền tìm kiếm Google Drive. Vui lòng vào tab Cài đặt và bấm 'Kết nối' ở mục Google Drive.",
        }

    from ..providers.drive_provider import GoogleDriveProvider

    try:
        provider = GoogleDriveProvider(user_id=user_id)
        files = provider.search_files(
            query=query,
            file_type=file_type,
            shared_with_me=bool(shared_with_me),
            max_results=int(max_results or 10),
        )
        return {"provider": "google", "query": query, "count": len(files), "files": files}
    except Exception as exc:
        return {"error": "drive_api_error", "message": str(exc)}


registry.register(
    name="search_drive_files",
    description=(
        "Tìm kiếm tệp và bảng tính Google Sheets theo tên trên Google Drive (bao gồm cả mục 'Shared with me' / Được chia sẻ với tôi) "
        "để lấy file ID (spreadsheet_id) phục vụ đọc hoặc chỉnh sửa."
    ),
    risk_level=RiskLevel.READ,
    parameters={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Từ khóa tên tệp hoặc tên bảng tính cần tìm (ví dụ: 'tân nguyệt', 'báo cáo')",
            },
            "file_type": {
                "type": "string",
                "description": "Tùy chọn lọc loại tệp: 'sheet', 'doc', 'slide', 'pdf', hoặc 'folder'",
            },
            "shared_with_me": {
                "type": "boolean",
                "description": "Đặt true nếu chỉ muốn tìm trong mục 'Được chia sẻ với tôi' (Shared with me)",
            },
            "max_results": {
                "type": "integer",
                "description": "Số kết quả tối đa (mặc định 10, tối đa 20)",
            },
        },
        "required": ["query"],
    },
    execute_fn=search_drive_files_handler,
)


def read_drive_file_handler(
    file_id: str,
    max_chars: int = 8000,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Đọc nội dung văn bản của Google Docs, Google Sheets (CSV) hoặc tệp văn bản trên Google Drive."""
    if not _use_google_drive():
        return {
            "provider": "mock",
            "id": file_id,
            "name": "Tài liệu mẫu",
            "mime_type": "application/vnd.google-apps.document",
            "content": f"[Dữ liệu mẫu] Nội dung xem trước cho tệp {file_id}.",
            "total_chars": 48,
            "truncated": False,
        }

    user_id = user.get("id") if isinstance(user, dict) else getattr(user, "id", None)
    if not user_id:
        return {
            "error": "drive_not_connected",
            "message": "Vui lòng đăng nhập và kết nối Google Drive trong mục Cài đặt.",
        }

    token_row = get_user_google_token(user_id)
    granted = set((token_row.get("scopes") or "").split()) if token_row else set()
    if not token_row or DRIVE_READONLY_SCOPE not in granted:
        return {
            "error": "drive_not_connected",
            "message": "Tài khoản của bạn chưa cấp quyền đọc nội dung Google Drive (drive.readonly). Vui lòng vào tab Cài đặt và bấm 'Kết nối Drive'.",
        }

    from ..providers.drive_provider import GoogleDriveProvider

    try:
        provider = GoogleDriveProvider(user_id=user_id)
        data = provider.read_file_content(file_id=file_id, max_chars=int(max_chars or 8000))
        return {"provider": "google", **data}
    except Exception as exc:
        return {"error": "drive_api_error", "message": str(exc)}


registry.register(
    name="read_drive_file",
    description=(
        "Đọc và hiển thị trực tiếp nội dung của một tệp Google Docs, Google Sheets (dạng bảng CSV), "
        "Google Slides hoặc tệp văn bản trên Google Drive bằng file_id (lấy từ search_drive_files)."
    ),
    risk_level=RiskLevel.READ,
    parameters={
        "type": "object",
        "properties": {
            "file_id": {
                "type": "string",
                "description": "ID của tệp trên Google Drive (lấy từ kết quả search_drive_files hoặc từ URL)",
            },
            "max_chars": {
                "type": "integer",
                "description": "Số ký tự tối đa cần đọc (mặc định 8000, tối đa 20000)",
            },
        },
        "required": ["file_id"],
    },
    execute_fn=read_drive_file_handler,
)
