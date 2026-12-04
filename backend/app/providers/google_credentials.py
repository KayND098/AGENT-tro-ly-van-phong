"""
backend/app/providers/google_credentials.py
Helper dùng chung để dựng Google API service (Gmail, Calendar, Sheets) từ token mã hóa
trong bảng user_google_tokens của từng user_id.
- Tự động làm mới (refresh) token khi hết hạn và cập nhật lại vào SQLite (mã hóa Fernet).
- Đọc client_id/client_secret từ GOOGLE_WEB_CLIENT_FILE, tuyệt đối không lưu client_secret trong DB.
- Che giấu mọi token/secret khỏi log và thông báo lỗi.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .gmail_provider import sanitize_sensitive_data

logger = logging.getLogger(__name__)


def build_google_service(
    api_name: str,
    api_version: str,
    token_data: Optional[Dict[str, Any]],
    user_id: Optional[int] = None,
) -> Optional[Any]:
    """
    Khởi tạo Google API client resource cho `api_name` (`gmail`, `calendar`, `sheets`)
    dựa trên `token_data` riêng của `user_id`.
    """
    if not token_data or not token_data.get("access_token"):
        return None

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from ..auth.config import get_web_client_credentials

        expiry = None
        if token_data.get("expiry"):
            try:
                expiry_dt = datetime.fromisoformat(token_data["expiry"])
                if expiry_dt.tzinfo is not None:
                    expiry_dt = expiry_dt.astimezone(timezone.utc).replace(tzinfo=None)
                expiry = expiry_dt
            except Exception:
                expiry = None

        scopes_val = token_data.get("scopes") or []
        if isinstance(scopes_val, str):
            scopes_val = scopes_val.split()

        web_client_id, web_client_secret = get_web_client_credentials()

        creds = Credentials(
            token=token_data.get("access_token"),
            refresh_token=token_data.get("refresh_token"),
            token_uri=token_data.get("token_uri") or "https://oauth2.googleapis.com/token",
            client_id=web_client_id or token_data.get("client_id"),
            client_secret=web_client_secret,
            scopes=scopes_val,
            expiry=expiry,
        )

        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                if user_id is not None:
                    from ..auth.db_auth import upsert_user_google_token

                    expiry_iso = creds.expiry.replace(tzinfo=timezone.utc).isoformat() if creds.expiry else None
                    # Bảo toàn danh sách scope hiện có khi refresh
                    refreshed_scopes = creds.scopes if isinstance(creds.scopes, (list, tuple, set)) else scopes_val
                    scopes_str = " ".join(s for s in refreshed_scopes if s) or " ".join(scopes_val)
                    upsert_user_google_token(
                        user_id=user_id,
                        access_token=creds.token or "",
                        refresh_token=creds.refresh_token,
                        token_uri=getattr(creds, "token_uri", None),
                        client_id=getattr(creds, "client_id", None) or web_client_id,
                        scopes=scopes_str,
                        expiry=expiry_iso,
                    )
                    logger.info("Đã làm mới Google token (%s) cho user_id=%s.", api_name, user_id)
            except Exception as refresh_err:
                clean_err = sanitize_sensitive_data(str(refresh_err))
                logger.warning("Không thể làm mới Google token (%s): %s", api_name, clean_err)
                return None

        if not creds.valid:
            logger.warning("Google token (%s) không hợp lệ hoặc đã hết hạn.", api_name)
            return None

        return build(api_name, api_version, credentials=creds)
    except Exception as exc:
        clean_err = sanitize_sensitive_data(str(exc))
        logger.warning("Lỗi khởi tạo dịch vụ Google %s API: %s", api_name, clean_err)
        return None
