import logging
import os
import re
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from pathlib import Path
from .registry import registry, RiskLevel

logger = logging.getLogger(__name__)

# Nạp .env nếu chưa nạp (để EMAIL_PROVIDER có hiệu lực)
from dotenv import load_dotenv
_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
_env_path = _BACKEND_DIR / ".env"
if _env_path.exists():
    load_dotenv(dotenv_path=_env_path)
else:
    _root_env = _BACKEND_DIR.parent / ".env"
    if _root_env.exists():
        load_dotenv(dotenv_path=_root_env)


class MockEmailProvider:
    """Provider giả lập dùng dữ liệu in-memory để kiểm thử và phát triển."""

    def __init__(self):
        self.inbox = [
            {
                "id": "msg_001",
                "from": "minh.nguyen@company.com",
                "to": "me@company.com",
                "subject": "Báo cáo doanh thu quý 3",
                "body": "Chào anh, em gửi báo cáo doanh thu quý 3 đính kèm trong sheet Doanh thu nhé.",
                "date": "2026-10-30 09:30:00",
            },
            {
                "id": "msg_002",
                "from": "minh.nguyen@company.com",
                "to": "me@company.com",
                "subject": "Lịch họp dự án tuần tới",
                "body": "Anh xem sắp xếp họp thảo luận về tính năng xác nhận an toàn vào sáng thứ Tư nhé.",
                "date": "2026-11-01 14:15:00",
            },
            {
                "id": "msg_003",
                "from": "lan.tran@company.com",
                "to": "me@company.com",
                "subject": "Yêu cầu tài liệu quy trình",
                "body": "Nhờ anh chia sẻ tài liệu quy trình vận hành mới nhất.",
                "date": "2026-11-02 11:00:00",
            },
        ]
        self.drafts = []
        self.sent = []

    def search_email(self, query: str) -> List[Dict[str, Any]]:
        q = query.lower()
        results = []
        for msg in self.inbox + self.sent:
            if (
                q in msg["from"].lower()
                or q in msg["to"].lower()
                or q in msg["subject"].lower()
                or q in msg["body"].lower()
            ):
                results.append(msg)
        return results

    def create_draft(self, to: str, subject: str, body: str) -> Dict[str, Any]:
        draft_id = f"draft_{len(self.drafts) + 1:03d}"
        draft = {
            "id": draft_id,
            "to": to,
            "subject": subject,
            "body": body,
            "status": "draft",
        }
        self.drafts.append(draft)
        return {"success": True, "draft_id": draft_id, "message": "Đã tạo thư nháp thành công."}

    def send_email(self, to: str, subject: str, body: str, cc: Optional[str] = None) -> Dict[str, Any]:
        msg_id = f"sent_{len(self.sent) + 1:03d}"
        msg = {
            "id": msg_id,
            "from": "me@company.com",
            "to": to,
            "cc": cc or "",
            "subject": subject,
            "body": body,
            "status": "sent",
        }
        self.sent.append(msg)
        return {
            "success": True,
            "message_id": msg_id,
            "status": "sent",
            "to": to,
            "cc": cc or "",
            "subject": subject,
        }


# Instance mock dùng chung – các test truy cập trực tiếp `email.email_provider`
# để kiểm tra trạng thái sent/drafts (tương thích với toàn bộ test cũ)
mock_email_provider = MockEmailProvider()

# Alias giữ tương thích ngược với toàn bộ test cũ
email_provider = mock_email_provider


def _is_demo_mode() -> bool:
    try:
        from ..auth.config import is_demo_mode
        return is_demo_mode()
    except Exception:
        return os.getenv("AUTH_MODE", "google").strip().lower() == "demo"


def get_email_provider():
    """
    Factory: chọn provider theo biến môi trường EMAIL_PROVIDER.
    - Ở chế độ demo (AUTH_MODE=demo): ép dùng MockEmailProvider, không bao giờ đọc token.json.
    - EMAIL_PROVIDER=mock (mặc định): dùng MockEmailProvider.
    - EMAIL_PROVIDER=google: thử dùng GmailProvider;
      nếu thiếu client_secret.json hoặc token.json hoặc xảy ra lỗi thì
      tự động fallback về MockEmailProvider kèm cảnh báo thân thiện (không crash).
    """
    if _is_demo_mode():
        return mock_email_provider

    provider_name = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()
    if provider_name != "google":
        return mock_email_provider

    # Thử khởi tạo GmailProvider
    try:
        from ..providers.gmail_provider import GmailProvider, DEFAULT_CLIENT_SECRET_FILE, DEFAULT_TOKEN_FILE
        gp = GmailProvider()
        if not DEFAULT_CLIENT_SECRET_FILE.exists():
            logger.warning(
                "⚠️  EMAIL_PROVIDER=google nhưng không tìm thấy client_secret.json tại '%s'. "
                "Hệ thống tự động sử dụng MockEmailProvider. "
                "Chạy 'python backend/google_login.py' để đăng nhập.",
                DEFAULT_CLIENT_SECRET_FILE,
            )
            return mock_email_provider
        if not DEFAULT_TOKEN_FILE.exists():
            logger.warning(
                "⚠️  EMAIL_PROVIDER=google nhưng chưa có token.json tại '%s'. "
                "Hệ thống tự động sử dụng MockEmailProvider. "
                "Chạy 'python backend/google_login.py' để đăng nhập.",
                DEFAULT_TOKEN_FILE,
            )
            return mock_email_provider
        logger.info("GmailProvider đã sẵn sàng (scope: gmail.readonly).")
        return gp
    except ImportError as exc:
        logger.warning(
            "⚠️  Không thể import GmailProvider (%s). Fallback về MockEmailProvider.",
            str(exc),
        )
        return mock_email_provider
    except Exception as exc:
        logger.warning(
            "⚠️  Lỗi khi khởi tạo GmailProvider (%s: %s). Fallback về MockEmailProvider.",
            type(exc).__name__,
            str(exc),
        )
        return mock_email_provider


def search_email_handler(query: str, user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Handler tìm kiếm email.
    - Ở chế độ demo (AUTH_MODE=demo): ép MockEmailProvider.
    - Khi EMAIL_PROVIDER=mock: dùng MockEmailProvider.
    - Khi EMAIL_PROVIDER=google: lấy token theo user["id"] từ DB SQLite (user_google_tokens).
      Nếu chưa kết nối Gmail, trả thông báo thân thiện yêu cầu kết nối qua menu tài khoản.
    """
    provider_name = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()

    if _is_demo_mode() or provider_name != "google":
        provider = get_email_provider()
        try:
            emails = provider.search_email(query=query)
            return {"query": query, "count": len(emails), "emails": emails}
        except Exception as exc:
            logger.exception("Lỗi khi tìm kiếm email qua %s: %s", type(provider).__name__, type(exc).__name__)
            return {
                "query": query,
                "count": 0,
                "emails": [],
                "error": "Không thể tìm kiếm email lúc này. Vui lòng thử lại hoặc kiểm tra kết nối tài khoản Google.",
            }

    # EMAIL_PROVIDER == 'google'
    user_id = user.get("id") if isinstance(user, dict) else None
    if user_id is None:
        err_msg = "Tài khoản của bạn chưa kết nối Gmail. Vui lòng mở menu tài khoản ở góc trên bên phải và chọn 'Kết nối Gmail'."
        return {
            "query": query,
            "count": 0,
            "emails": [],
            "error": "gmail_not_connected",
            "message": err_msg,
        }

    # Kiểm tra token riêng của user trong DB
    token_data = None
    try:
        from ..auth.db_auth import get_user_google_token
        token_data = get_user_google_token(user_id)
    except Exception as exc:
        logger.warning("Không thể đọc user_google_token từ DB: %s", type(exc).__name__)

    if not token_data or not token_data.get("access_token"):
        err_msg = "Tài khoản của bạn chưa kết nối Gmail. Vui lòng mở menu tài khoản ở góc trên bên phải và chọn 'Kết nối Gmail'."
        return {
            "query": query,
            "count": 0,
            "emails": [],
            "error": "gmail_not_connected",
            "message": err_msg,
        }

    from ..providers.gmail_provider import GMAIL_READONLY_SCOPE, GmailProvider, sanitize_sensitive_data
    granted_scopes = set((token_data.get("scopes") or "").split())
    if GMAIL_READONLY_SCOPE not in granted_scopes:
        err_msg = "Tài khoản của bạn chưa cấp quyền đọc thư. Vui lòng mở Cài đặt và kết nối Gmail."
        return {
            "query": query,
            "count": 0,
            "emails": [],
            "error": "gmail_not_connected",
            "message": err_msg,
        }

    # Dùng đúng provider theo token của user; tuyệt đối không fallback về token.json chung hay mock
    provider = GmailProvider(token_data=token_data, user_id=user_id)

    try:
        emails = provider.search_email(query=query)
        return {"query": query, "count": len(emails), "emails": emails}
    except Exception as exc:
        clean_err = sanitize_sensitive_data(str(exc))
        logger.warning("Lỗi khi tìm kiếm email qua GmailProvider: %s", clean_err)
        err_msg = "Kết nối Gmail đã hết hạn hoặc không thể truy cập. Vui lòng kết nối lại Gmail trong menu tài khoản."
        return {
            "query": query,
            "count": 0,
            "emails": [],
            "error": "gmail_not_connected",
            "message": err_msg,
        }


def create_draft_handler(
    to: str,
    subject: str,
    body: str,
    cc: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Tạo thư nháp (mức reversible, chưa gửi đi).
    - Ở chế độ demo hoặc EMAIL_PROVIDER != 'google': dùng MockEmailProvider.
    - Ở chế độ EMAIL_PROVIDER=google: kiểm tra kết nối Gmail và scope gmail.compose của user_id,
      gọi GmailProvider.create_draft_message().
    """
    validation_err = _validate_send_payload(to=to, subject=subject, body=body, cc=cc)
    if validation_err:
        return validation_err

    provider_name = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()
    if _is_demo_mode() or provider_name != "google":
        return mock_email_provider.create_draft(to=to, subject=subject, body=body)

    user_id = user.get("id") if isinstance(user, dict) else None
    if user_id is None:
        return _fail_send("gmail_not_connected", "Tài khoản chưa kết nối Gmail. Vui lòng kết nối Gmail trong Cài đặt.")

    token_data = None
    sender_email = (user.get("email") or "").strip().lower() if isinstance(user, dict) else ""
    try:
        from ..auth.db_auth import get_user_google_token
        token_data = get_user_google_token(user_id)
    except Exception as exc:
        logger.warning("Không thể đọc token Gmail từ DB khi tạo draft: %s", type(exc).__name__)

    if not token_data or not token_data.get("access_token"):
        return _fail_send("gmail_not_connected", "Tài khoản chưa kết nối Gmail. Vui lòng vào Cài đặt để kết nối.")

    from ..providers.gmail_provider import GMAIL_COMPOSE_SCOPE, GmailProvider, sanitize_sensitive_data
    granted_scopes = set((token_data.get("scopes") or "").split())
    if GMAIL_COMPOSE_SCOPE not in granted_scopes:
        return _fail_send(
            "gmail_draft_scope_missing",
            "Bạn chưa cấp quyền tạo thư nháp Gmail. Vui lòng vào Cài đặt -> Google Workspace và bấm 'Bật tạo thư nháp'.",
        )

    provider = GmailProvider(token_data=token_data, user_id=user_id)
    try:
        return provider.create_draft_message(
            to=to,
            cc=cc,
            subject=subject,
            body=body,
            sender_email=sender_email or None,
        )
    except Exception as exc:
        clean_err = sanitize_sensitive_data(str(exc))
        logger.warning("Tạo thư nháp qua GmailProvider thất bại: %s", clean_err)
        return _fail_send("draft_failed", "Không thể tạo thư nháp Gmail lúc này. Vui lòng kiểm tra kết nối Gmail.")


_EMAIL_RE = re.compile(r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$")


def _parse_recipients(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    return [part.strip().lower() for part in str(raw).split(",") if part.strip()]


def _get_allowlist() -> List[str]:
    raw = os.getenv("EMAIL_SEND_ALLOWLIST", "").strip()
    if not raw:
        return ["self"]
    items = [item.strip().lower() for item in raw.split(",") if item.strip()]
    return items or ["self"]


def _find_disallowed_recipients(recipients: List[str], sender_email: str) -> List[str]:
    allowlist = _get_allowlist()
    if "*" in allowlist:
        logger.warning("⚠️ CẢNH BÁO AN TOÀN: EMAIL_SEND_ALLOWLIST='*' đang mở gửi email tới mọi địa chỉ.")
        return []
    sender_norm = (sender_email or "").strip().lower()
    disallowed: List[str] = []
    for rcpt in recipients:
        allowed = False
        for entry in allowlist:
            if entry == "self" and sender_norm and rcpt == sender_norm:
                allowed = True
                break
            if entry.startswith("@") and rcpt.endswith(entry):
                allowed = True
                break
            if rcpt == entry:
                allowed = True
                break
        if not allowed:
            disallowed.append(rcpt)
    return disallowed


def _count_sent_today(user_id: int) -> int:
    from ..db import get_connection
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) FROM audit_log
            WHERE user_id = ?
              AND tool_name = 'send_email'
              AND action_type = 'APPROVED'
              AND status = 'SUCCESS'
              AND created_at >= ?
            """,
            (user_id, today_start),
        ).fetchone()
        return int(row[0]) if row else 0


def _fail_send(error_code: str, message: str) -> Dict[str, Any]:
    return {"success": False, "error": error_code, "message": message}


def _validate_send_payload(
    to: str,
    subject: str,
    body: str,
    cc: Optional[str] = None,
    bcc: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if bcc is not None and str(bcc).strip():
        return _fail_send("bcc_not_supported", "Hệ thống không hỗ trợ gửi Bcc.")

    for field_val in (to, cc or "", subject):
        if "\n" in str(field_val) or "\r" in str(field_val):
            return _fail_send("invalid_header", "Tiêu đề và địa chỉ email không được chứa ký tự xuống dòng.")

    if len(subject or "") > 200:
        return _fail_send("subject_too_long", "Tiêu đề email tối đa 200 ký tự.")
    if len(body or "") > 20000:
        return _fail_send("body_too_long", "Nội dung email tối đa 20.000 ký tự.")

    to_list = _parse_recipients(to)
    cc_list = _parse_recipients(cc)
    if not to_list:
        return _fail_send("invalid_recipient", "Vui lòng nhập ít nhất một địa chỉ người nhận.")

    all_recipients = to_list + cc_list
    if len(all_recipients) > 5:
        return _fail_send("too_many_recipients", "Tối đa 5 người nhận (To + Cc).")

    for rcpt in all_recipients:
        if not _EMAIL_RE.match(rcpt):
            return _fail_send("invalid_recipient", f"Địa chỉ email không hợp lệ: {rcpt}")

    return None


def send_email_handler(
    to: str,
    subject: str,
    body: str,
    cc: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Thực thi gửi email sau khi người dùng đã bấm Duyệt.
    - Ở chế độ demo hoặc EMAIL_PROVIDER=mock: dùng MockEmailProvider, tuyệt đối không liên lạc Google.
    - Ở chế độ EMAIL_PROVIDER=google: kiểm tra đầy đủ 5 hàng rào bảo mật trước khi gọi GmailProvider.send_message.
    """
    validation_err = _validate_send_payload(to=to, subject=subject, body=body, cc=cc, bcc=kwargs.get("bcc"))
    if validation_err:
        return validation_err

    provider_name = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()
    if _is_demo_mode() or provider_name != "google":
        return mock_email_provider.send_email(to=to, subject=subject, body=body, cc=cc)

    # Hàng rào (a): EMAIL_SEND_ENABLED (mặc định false)
    send_enabled = os.getenv("EMAIL_SEND_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")
    if not send_enabled:
        return _fail_send("send_disabled", "Tính năng gửi email thật đang tắt (EMAIL_SEND_ENABLED=false).")

    # Hàng rào (e): Kiểm tra user, kết nối Gmail và scope gmail.send
    user_id = user.get("id") if isinstance(user, dict) else None
    if user_id is None:
        return _fail_send("gmail_not_connected", "Tài khoản chưa kết nối Gmail. Vui lòng kết nối Gmail và bấm 'Cho phép gửi email'.")

    token_data = None
    sender_email = (user.get("email") or "").strip().lower() if isinstance(user, dict) else ""
    try:
        from ..auth.db_auth import get_user_google_token, get_user_by_id
        token_data = get_user_google_token(user_id)
        if not sender_email:
            db_user = get_user_by_id(user_id)
            if db_user:
                sender_email = (db_user.get("email") or "").strip().lower()
    except Exception as exc:
        logger.warning("Không thể đọc thông tin token/user từ DB: %s", type(exc).__name__)

    if not token_data or not token_data.get("access_token"):
        return _fail_send(
            "gmail_not_connected",
            "Tài khoản chưa kết nối Gmail. Vui lòng vào Cài đặt kết nối Gmail và bấm 'Cho phép gửi email'.",
        )

    from ..providers.gmail_provider import GMAIL_SEND_SCOPE, GmailProvider, sanitize_sensitive_data
    granted_scopes = set((token_data.get("scopes") or "").split())
    if GMAIL_SEND_SCOPE not in granted_scopes:
        return _fail_send(
            "send_scope_missing",
            "Bạn chưa cấp quyền gửi email. Vui lòng vào Cài đặt hoặc thẻ xác nhận để bấm 'Cho phép gửi email'.",
        )

    # Hàng rào (b): EMAIL_SEND_ALLOWLIST (mặc định self)
    all_recipients = _parse_recipients(to) + _parse_recipients(cc)
    disallowed = _find_disallowed_recipients(all_recipients, sender_email)
    if disallowed:
        return _fail_send(
            "recipient_not_allowed",
            f"Người nhận {', '.join(disallowed)} không nằm trong danh sách cho phép (EMAIL_SEND_ALLOWLIST).",
        )

    # Hàng rào (d): EMAIL_SEND_DAILY_LIMIT (mặc định 20/người/ngày)
    try:
        daily_limit = max(1, int(os.getenv("EMAIL_SEND_DAILY_LIMIT", "20")))
    except ValueError:
        daily_limit = 20
    if _count_sent_today(user_id) >= daily_limit:
        return _fail_send("daily_limit", f"Bạn đã đạt giới hạn gửi {daily_limit} email mỗi ngày.")

    # Thực thi gửi thật qua GmailProvider
    provider = GmailProvider(token_data=token_data, user_id=user_id)
    try:
        msg_id = provider.send_message(
            to=to,
            cc=cc,
            subject=subject,
            body=body,
            sender_email=sender_email or None,
        )
        return {
            "success": True,
            "message_id": msg_id,
            "status": "sent",
            "from": sender_email,
            "to": to,
            "cc": cc or "",
            "subject": subject,
        }
    except Exception as exc:
        clean_err = sanitize_sensitive_data(str(exc))
        logger.warning("Gửi email qua GmailProvider thất bại: %s", clean_err)
        return _fail_send("send_failed", "Không thể gửi email qua Gmail lúc này. Vui lòng kiểm tra kết nối Gmail.")


def send_email_preview(
    to: str,
    subject: str,
    body: str,
    cc: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
    **kwargs,
) -> Dict[str, Any]:
    sender_email = (user.get("email") or "").strip().lower() if isinstance(user, dict) else ""
    all_recipients = _parse_recipients(to) + _parse_recipients(cc)
    disallowed = _find_disallowed_recipients(all_recipients, sender_email) if sender_email else []
    return {
        "title": "Xác nhận gửi Email",
        "action_type": "send_email",
        "from": sender_email or "me@company.com",
        "to": to,
        "cc": cc or "",
        "subject": subject,
        "body": body,
        "disallowed_recipients": disallowed,
        "warning": "Email sẽ được gửi chính thức đến hộp thư của người nhận.",
    }


# ---------------------------------------------------------------------------
# Register tools
# ---------------------------------------------------------------------------
registry.register(
    name="search_email",
    description="Tìm kiếm email theo từ khóa người gửi, người nhận, tiêu đề hoặc nội dung.",
    risk_level=RiskLevel.READ,
    parameters={
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Từ khóa tìm kiếm"}},
        "required": ["query"],
    },
    execute_fn=search_email_handler,
)

registry.register(
    name="create_draft",
    description="Tạo bản nháp email mà không gửi đi.",
    risk_level=RiskLevel.REVERSIBLE,
    parameters={
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Địa chỉ người nhận"},
            "subject": {"type": "string", "description": "Tiêu đề email"},
            "body": {"type": "string", "description": "Nội dung email"},
        },
        "required": ["to", "subject", "body"],
    },
    execute_fn=create_draft_handler,
)

registry.register(
    name="send_email",
    description="Gửi email chính thức tới người nhận (yêu cầu xác nhận).",
    risk_level=RiskLevel.CONFIRM,
    parameters={
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Địa chỉ người nhận"},
            "cc": {"type": "string", "description": "Địa chỉ người nhận Cc (tùy chọn)"},
            "subject": {"type": "string", "description": "Tiêu đề email"},
            "body": {"type": "string", "description": "Nội dung email"},
        },
        "required": ["to", "subject", "body"],
    },
    execute_fn=send_email_handler,
    dry_run_fn=send_email_preview,
)
