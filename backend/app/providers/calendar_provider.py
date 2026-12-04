"""
backend/app/providers/calendar_provider.py
GoogleCalendarProvider kết nối Google Calendar API v3 theo từng người dùng.
- Chỉ dùng token riêng của user_id trong bảng user_google_tokens (scope calendar.events).
- create_event CHỈ được gọi sau khi người dùng bấm Duyệt qua ConfirmService.
"""
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .gmail_provider import sanitize_sensitive_data
from .google_credentials import build_google_service

logger = logging.getLogger(__name__)


def _to_rfc3339(dt_str: str) -> str:
    """
    Chuyển chuỗi thời gian thân thiện ('2026-12-05 09:00:00' hoặc ISO) sang RFC3339
    có múi giờ (mặc định +07:00 theo biến APP_TIMEZONE_OFFSET).
    """
    raw = (dt_str or "").strip()
    if not raw:
        return raw
    normalized = raw.replace(" ", "T")
    if re.search(r"(Z|[+-]\d{2}:\d{2})$", normalized):
        return normalized
    if len(normalized) == 16:  # YYYY-MM-DDTHH:MM
        normalized += ":00"
    offset = os.getenv("APP_TIMEZONE_OFFSET", "+07:00").strip() or "+07:00"
    return f"{normalized}{offset}"


class GoogleCalendarProvider:
    def __init__(
        self,
        token_data: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        calendar_id: Optional[str] = None,
        service: Optional[Any] = None,
    ):
        self.token_data = token_data
        self.user_id = user_id
        self.calendar_id = (calendar_id or os.getenv("GOOGLE_CALENDAR_ID", "primary")).strip() or "primary"
        self.service = service

    def _get_service(self):
        if self.service is not None:
            return self.service
        self.service = build_google_service("calendar", "v3", self.token_data, user_id=self.user_id)
        return self.service

    def list_events(self, query: Optional[str] = None, max_results: int = 10) -> List[Dict[str, Any]]:
        service = self._get_service()
        if not service:
            raise RuntimeError("Dịch vụ Google Calendar chưa sẵn sàng hoặc token đã hết hạn.")

        try:
            now_iso = datetime.now(timezone.utc).isoformat()
            params: Dict[str, Any] = {
                "calendarId": self.calendar_id,
                "timeMin": now_iso,
                "maxResults": max(1, min(int(max_results), 25)),
                "singleEvents": True,
                "orderBy": "startTime",
            }
            if query and query.strip():
                params["q"] = query.strip()

            resp = service.events().list(**params).execute()
            items = (resp or {}).get("items", [])
            results: List[Dict[str, Any]] = []
            for item in items:
                start_obj = item.get("start") or {}
                end_obj = item.get("end") or {}
                attendees_raw = item.get("attendees") or []
                results.append({
                    "id": item.get("id", ""),
                    "title": item.get("summary") or "(Không có tiêu đề)",
                    "start_time": start_obj.get("dateTime") or start_obj.get("date") or "",
                    "end_time": end_obj.get("dateTime") or end_obj.get("date") or "",
                    "attendees": [a.get("email", "") for a in attendees_raw if isinstance(a, dict) and a.get("email")],
                    "html_link": item.get("htmlLink", ""),
                })
            return results
        except Exception as exc:
            clean_err = sanitize_sensitive_data(str(exc))
            logger.warning("Lỗi khi đọc Google Calendar: %s", clean_err)
            raise RuntimeError(f"Lỗi khi tra cứu Google Calendar: {clean_err}") from None

    def create_event(
        self,
        title: str,
        start_time: str,
        end_time: str,
        attendees: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        service = self._get_service()
        if not service:
            raise RuntimeError("Dịch vụ Google Calendar chưa sẵn sàng hoặc token đã hết hạn.")

        tz_name = os.getenv("APP_TIMEZONE", "Asia/Ho_Chi_Minh").strip() or "Asia/Ho_Chi_Minh"
        clean_attendees = [a.strip() for a in (attendees or []) if isinstance(a, str) and a.strip()]
        body: Dict[str, Any] = {
            "summary": title.strip(),
            "start": {"dateTime": _to_rfc3339(start_time), "timeZone": tz_name},
            "end": {"dateTime": _to_rfc3339(end_time), "timeZone": tz_name},
        }
        if clean_attendees:
            body["attendees"] = [{"email": email} for email in clean_attendees]

        try:
            created = service.events().insert(
                calendarId=self.calendar_id,
                body=body,
                sendUpdates="all" if clean_attendees else "none",
            ).execute()
            start_obj = (created or {}).get("start") or {}
            end_obj = (created or {}).get("end") or {}
            return {
                "success": True,
                "provider": "google",
                "event": {
                    "id": (created or {}).get("id", ""),
                    "title": (created or {}).get("summary", title.strip()),
                    "start_time": start_obj.get("dateTime") or start_time,
                    "end_time": end_obj.get("dateTime") or end_time,
                    "attendees": clean_attendees,
                    "html_link": (created or {}).get("htmlLink", ""),
                },
            }
        except Exception as exc:
            clean_err = sanitize_sensitive_data(str(exc))
            logger.warning("Lỗi khi tạo sự kiện Google Calendar: %s", clean_err)
            raise RuntimeError(f"Lỗi khi tạo sự kiện Google Calendar: {clean_err}") from None
