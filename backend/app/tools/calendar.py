import logging
import os
from typing import Any, Dict, List, Optional

from .registry import RiskLevel, registry

logger = logging.getLogger(__name__)

MAX_EVENT_ATTENDEES = 20


class MockCalendarProvider:
    def __init__(self):
        self.events = [
            {
                "id": "evt_001",
                "title": "Họp giao ban tuần",
                "start_time": "2026-11-04 09:00:00",
                "end_time": "2026-11-04 10:00:00",
                "attendees": ["team@company.com"],
            },
            {
                "id": "evt_002",
                "title": "Thảo luận quy trình Trợ lý AI",
                "start_time": "2026-11-04 14:00:00",
                "end_time": "2026-11-04 15:30:00",
                "attendees": ["minh.nguyen@company.com", "me@company.com"],
            },
        ]

    def list_events(self, query: Optional[str] = None) -> List[Dict[str, Any]]:
        if not query:
            return self.events
        q = query.lower()
        return [e for e in self.events if q in e["title"].lower()]

    def create_event(
        self,
        title: str,
        start_time: str,
        end_time: str,
        attendees: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        evt_id = f"evt_{len(self.events) + 1:03d}"
        event = {
            "id": evt_id,
            "title": title,
            "start_time": start_time,
            "end_time": end_time,
            "attendees": attendees or [],
        }
        self.events.append(event)
        return {"success": True, "provider": "mock", "event": event}


calendar_provider = MockCalendarProvider()


def _is_demo_mode() -> bool:
    try:
        from ..auth.config import is_demo_mode
        return is_demo_mode()
    except Exception:
        return os.getenv("AUTH_MODE", "google").strip().lower() == "demo"


def _use_google_calendar() -> bool:
    if _is_demo_mode():
        return False
    return os.getenv("CALENDAR_PROVIDER", "mock").strip().lower() == "google"


def _get_user_calendar_token(user: Optional[Dict[str, Any]]) -> tuple[Optional[Dict[str, Any]], Optional[int], Optional[str]]:
    user_id = user.get("id") if isinstance(user, dict) else None
    if user_id is None:
        return None, None, "Tài khoản chưa kết nối Google Calendar. Vui lòng vào Cài đặt để kết nối."

    try:
        from ..auth.config import CALENDAR_EVENTS_SCOPE
        from ..auth.db_auth import get_user_google_token
        token_data = get_user_google_token(user_id)
    except Exception as exc:
        logger.warning("Không thể đọc token Google Calendar từ DB: %s", type(exc).__name__)
        return None, user_id, "Không thể kiểm tra kết nối Google Calendar lúc này."

    if not token_data or not token_data.get("access_token"):
        return None, user_id, "Tài khoản của bạn chưa kết nối Google Calendar. Vui lòng vào Cài đặt -> Google Workspace để kết nối."

    granted_scopes = set((token_data.get("scopes") or "").split())
    if CALENDAR_EVENTS_SCOPE not in granted_scopes:
        return None, user_id, "Bạn chưa cấp quyền Google Calendar. Vui lòng vào Cài đặt và bấm 'Kết nối Google Calendar'."

    return token_data, user_id, None


def _normalize_attendees(attendees: Optional[List[str]]) -> List[str]:
    if not attendees:
        return []
    return [a.strip() for a in attendees if isinstance(a, str) and a.strip()]


def list_events_handler(query: Optional[str] = None, user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not _use_google_calendar():
        events = calendar_provider.list_events(query=query)
        return {"count": len(events), "events": events, "provider": "mock"}

    token_data, user_id, err_msg = _get_user_calendar_token(user)
    if err_msg:
        return {"count": 0, "events": [], "error": "calendar_not_connected", "message": err_msg}

    from ..providers.calendar_provider import GoogleCalendarProvider
    from ..providers.gmail_provider import sanitize_sensitive_data

    provider = GoogleCalendarProvider(token_data=token_data, user_id=user_id)
    try:
        events = provider.list_events(query=query)
        return {"count": len(events), "events": events, "provider": "google"}
    except Exception as exc:
        logger.warning("Lỗi đọc Google Calendar: %s", sanitize_sensitive_data(str(exc)))
        return {
            "count": 0,
            "events": [],
            "error": "calendar_not_connected",
            "message": "Kết nối Google Calendar đã hết hạn hoặc không thể truy cập. Vui lòng kết nối lại trong Cài đặt.",
        }


def create_event_handler(
    title: str,
    start_time: str,
    end_time: str,
    attendees: Optional[List[str]] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    clean_attendees = _normalize_attendees(attendees)
    if len(clean_attendees) > MAX_EVENT_ATTENDEES:
        return {
            "success": False,
            "error": "too_many_attendees",
            "message": f"Tối đa {MAX_EVENT_ATTENDEES} người tham dự cho mỗi sự kiện.",
        }

    if not _use_google_calendar():
        return calendar_provider.create_event(
            title=title.strip(),
            start_time=start_time.strip(),
            end_time=end_time.strip(),
            attendees=clean_attendees,
        )

    token_data, user_id, err_msg = _get_user_calendar_token(user)
    if err_msg:
        return {"success": False, "error": "calendar_not_connected", "message": err_msg}

    from ..providers.calendar_provider import GoogleCalendarProvider
    from ..providers.gmail_provider import sanitize_sensitive_data

    provider = GoogleCalendarProvider(token_data=token_data, user_id=user_id)
    try:
        return provider.create_event(
            title=title.strip(),
            start_time=start_time.strip(),
            end_time=end_time.strip(),
            attendees=clean_attendees,
        )
    except Exception as exc:
        logger.warning("Lỗi tạo sự kiện Google Calendar: %s", sanitize_sensitive_data(str(exc)))
        return {
            "success": False,
            "error": "calendar_create_failed",
            "message": "Không thể tạo sự kiện trên Google Calendar lúc này. Vui lòng kiểm tra kết nối.",
        }


def create_event_preview(
    title: str,
    start_time: str,
    end_time: str,
    attendees: Optional[List[str]] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    provider_label = "google" if _use_google_calendar() else "mock"
    return {
        "title": "Xác nhận tạo sự kiện Lịch",
        "action_type": "create_event",
        "provider": provider_label,
        "event_title": title.strip(),
        "start_time": start_time.strip(),
        "end_time": end_time.strip(),
        "attendees": _normalize_attendees(attendees),
        "warning": (
            "Sự kiện sẽ được ghi nhận vào Google Calendar chính của bạn và gửi thư mời tới người tham dự."
            if provider_label == "google"
            else "Sự kiện sẽ được ghi nhận vào Lịch mẫu (mock) sau khi bạn duyệt."
        ),
    }


registry.register(
    name="list_events",
    description="Xem danh sách sự kiện lịch.",
    risk_level=RiskLevel.READ,
    parameters={
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Từ khóa tìm kiếm sự kiện"}},
    },
    execute_fn=list_events_handler,
)

registry.register(
    name="create_event",
    description="Tạo sự kiện mới trong Google Calendar (yêu cầu xác nhận).",
    risk_level=RiskLevel.CONFIRM,
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Tên sự kiện"},
            "start_time": {"type": "string", "description": "Thời gian bắt đầu (YYYY-MM-DD HH:MM:SS)"},
            "end_time": {"type": "string", "description": "Thời gian kết thúc (YYYY-MM-DD HH:MM:SS)"},
            "attendees": {"type": "array", "items": {"type": "string"}, "description": "Danh sách email tham dự"},
        },
        "required": ["title", "start_time", "end_time"],
    },
    execute_fn=create_event_handler,
    dry_run_fn=create_event_preview,
)
