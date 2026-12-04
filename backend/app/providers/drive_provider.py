"""
backend/app/providers/drive_provider.py
Google Drive API v3 (chỉ đọc metadata - drive.metadata.readonly) cho từng user_id:
- Tìm kiếm file theo tên trên cả "My Drive" và "Shared with me".
- Hỗ trợ lọc theo loại file (sheet/spreadsheet, doc, pdf, folder) để lấy nhanh spreadsheet_id.
"""
import logging
from typing import Any, Dict, List, Optional

from ..auth.db_auth import get_user_google_token
from .gmail_provider import sanitize_sensitive_data
from .google_credentials import build_google_service

logger = logging.getLogger(__name__)

_MIME_ALIASES = {
    "sheet": "application/vnd.google-apps.spreadsheet",
    "sheets": "application/vnd.google-apps.spreadsheet",
    "spreadsheet": "application/vnd.google-apps.spreadsheet",
    "doc": "application/vnd.google-apps.document",
    "docs": "application/vnd.google-apps.document",
    "document": "application/vnd.google-apps.document",
    "slide": "application/vnd.google-apps.presentation",
    "slides": "application/vnd.google-apps.presentation",
    "pdf": "application/pdf",
    "folder": "application/vnd.google-apps.folder",
}


def _escape_drive_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


class GoogleDriveProvider:
    def __init__(self, user_id: int):
        self.user_id = user_id

    def _service(self):
        token_data = get_user_google_token(self.user_id)
        service = build_google_service(
            api_name="drive",
            api_version="v3",
            token_data=token_data,
            user_id=self.user_id,
        )
        if service is None:
            raise RuntimeError("Token Google Drive chưa sẵn sàng hoặc đã hết hạn. Vui lòng kết nối lại trong mục Cài đặt.")
        return service

    def search_files(
        self,
        query: str,
        file_type: Optional[str] = None,
        shared_with_me: bool = False,
        max_results: int = 10,
    ) -> List[Dict[str, Any]]:
        """Tìm kiếm file trên Google Drive (bao gồm cả mục Shared with me)."""
        clean_q = (query or "").strip()
        clauses = ["trashed = false"]
        if clean_q:
            clauses.append(f"name contains '{_escape_drive_query(clean_q)}'")
        if shared_with_me:
            clauses.append("sharedWithMe = true")
        if file_type:
            ft_key = file_type.strip().lower()
            mime = _MIME_ALIASES.get(ft_key, ft_key if "/" in ft_key else "")
            if mime:
                clauses.append(f"mimeType = '{_escape_drive_query(mime)}'")

        q_expr = " and ".join(clauses)
        limit = max(1, min(int(max_results or 10), 20))

        try:
            service = self._service()
            resp = (
                service.files()
                .list(
                    q=q_expr,
                    pageSize=limit,
                    fields="files(id, name, mimeType, webViewLink, modifiedTime, shared, owners(displayName, emailAddress))",
                    orderBy="modifiedTime desc",
                    includeItemsFromAllDrives=True,
                    supportsAllDrives=True,
                )
                .execute()
            )
            files = resp.get("files", []) or []
            results: List[Dict[str, Any]] = []
            for f in files:
                owners = [
                    o.get("displayName") or o.get("emailAddress") or ""
                    for o in (f.get("owners") or [])
                    if isinstance(o, dict)
                ]
                results.append({
                    "id": f.get("id", ""),
                    "name": f.get("name", ""),
                    "mime_type": f.get("mimeType", ""),
                    "web_view_link": f.get("webViewLink", ""),
                    "modified_time": f.get("modifiedTime", ""),
                    "shared": bool(f.get("shared", False)),
                    "owners": [o for o in owners if o],
                })
            return results
        except RuntimeError:
            raise
        except Exception as exc:
            safe_err = sanitize_sensitive_data(str(exc))
            logger.exception("GoogleDriveProvider.search_files lỗi: %s", safe_err, exc_info=False)
            raise RuntimeError(f"Không thể tìm kiếm trên Google Drive: {safe_err}") from exc

    def read_file_content(self, file_id: str, max_chars: int = 8000) -> Dict[str, Any]:
        """
        Đọc nội dung văn bản của Google Docs (export text/plain), Google Sheets (export text/csv)
        hoặc tệp văn bản thuần trên Google Drive (chỉ đọc - drive.readonly).
        """
        clean_id = (file_id or "").strip()
        if not clean_id:
            raise ValueError("Thiếu file_id cần đọc.")
        limit = max(500, min(int(max_chars or 8000), 20000))

        try:
            service = self._service()
            meta = (
                service.files()
                .get(
                    fileId=clean_id,
                    fields="id, name, mimeType, webViewLink, modifiedTime",
                    supportsAllDrives=True,
                )
                .execute()
            )
            mime = meta.get("mimeType", "")
            raw_bytes: bytes = b""

            if mime == "application/vnd.google-apps.document":
                raw_bytes = service.files().export(fileId=clean_id, mimeType="text/plain").execute()
            elif mime == "application/vnd.google-apps.spreadsheet":
                raw_bytes = service.files().export(fileId=clean_id, mimeType="text/csv").execute()
            elif mime == "application/vnd.google-apps.presentation":
                raw_bytes = service.files().export(fileId=clean_id, mimeType="text/plain").execute()
            elif mime.startswith("text/") or mime in ("application/json", "application/xml"):
                raw_bytes = service.files().get_media(fileId=clean_id).execute()
            else:
                raise RuntimeError(
                    f"Định dạng tệp '{mime}' chưa hỗ trợ đọc trực tiếp nội dung (hỗ trợ Google Docs, Google Sheets, Slides và tệp văn bản)."
                )

            if isinstance(raw_bytes, str):
                text = raw_bytes
            else:
                text = (raw_bytes or b"").decode("utf-8-sig", errors="replace")

            truncated = len(text) > limit
            content = text[:limit] + ("\n\n… (đã rút gọn nội dung)" if truncated else "")
            return {
                "id": meta.get("id", clean_id),
                "name": meta.get("name", ""),
                "mime_type": mime,
                "web_view_link": meta.get("webViewLink", ""),
                "modified_time": meta.get("modifiedTime", ""),
                "content": content,
                "total_chars": len(text),
                "truncated": truncated,
            }
        except (RuntimeError, ValueError):
            raise
        except Exception as exc:
            safe_err = sanitize_sensitive_data(str(exc))
            logger.exception("GoogleDriveProvider.read_file_content lỗi: %s", safe_err, exc_info=False)
            raise RuntimeError(f"Không thể đọc nội dung tệp trên Google Drive: {safe_err}") from exc
