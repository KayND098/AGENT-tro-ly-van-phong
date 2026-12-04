"""
backend/app/auth/router.py
Routes xác thực Google OAuth 2.0 (chỉ scope danh tính: openid, email, profile).
Tuyệt đối không log token, code, state, nonce, cookie hay nội dung thư.
"""
import logging
import os
import re
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from .config import (
    ALL_WORKSPACE_SCOPES,
    CALENDAR_EVENTS_SCOPE,
    DRIVE_READONLY_SCOPE,
    GMAIL_COMPOSE_SCOPE,
    GMAIL_READONLY_SCOPE,
    GMAIL_SEND_SCOPE,
    IDENTITY_SCOPES,
    SHEETS_SCOPE,
    get_allowed_emails,
    get_app_base_url,
    get_session_days,
    get_web_client_file,
    is_demo_mode,
)
from .db_auth import (
    create_session,
    delete_session,
    delete_user_google_token,
    get_or_create_demo_user,
    get_session_user,
    get_user_by_id,
    get_user_google_token,
    init_auth_tables,
    upsert_user,
    upsert_user_google_token,
)
from .state_store import consume_state, consume_state_with_status, create_state, save_state

logger = logging.getLogger(__name__)


def _sanitize_oauth_log(text: str, code: str = "") -> str:
    """Loại bỏ thông tin nhạy cảm (token, code, secret) khỏi log."""
    if not text:
        return ""
    if code and len(code) > 3:
        text = text.replace(code, "[REDACTED_CODE]")
    text = re.sub(r'ya29\.[a-zA-Z0-9_\-]+', '[REDACTED_ACCESS_TOKEN]', text)
    text = re.sub(r'1//[a-zA-Z0-9_\-]+', '[REDACTED_REFRESH_TOKEN]', text)
    text = re.sub(r'Bearer\s+[a-zA-Z0-9_\-\.]+', 'Bearer [REDACTED_TOKEN]', text, flags=re.IGNORECASE)
    text = re.sub(r'GOCSPX-[a-zA-Z0-9_\-]+', '[REDACTED_CLIENT_SECRET]', text)
    text = re.sub(r'client_secret=[a-zA-Z0-9_\-\.]+', 'client_secret=[REDACTED_SECRET]', text, flags=re.IGNORECASE)
    text = re.sub(r'access_token=[a-zA-Z0-9_\-\.]+', 'access_token=[REDACTED_TOKEN]', text, flags=re.IGNORECASE)
    return text

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_NAME = "session_id"


# ---------------------------------------------------------------------------
# Cookie helper
# ---------------------------------------------------------------------------

def _set_session_cookie(response: Response, token: str, session_days: int, secure: bool) -> None:
    """Đặt cookie HttpOnly, SameSite=Lax. Secure chỉ khi APP_BASE_URL là https."""
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def _clear_session_cookie(response: Response, secure: bool) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/", secure=secure, httponly=True, samesite="lax")


# ---------------------------------------------------------------------------
# Dependency: require_user
# ---------------------------------------------------------------------------

def get_current_user(session_id: Optional[str] = Cookie(default=None, alias=COOKIE_NAME)):
    """
    Trả về dict user nếu cookie hợp lệ và phiên chưa hết hạn.
    Dùng làm dependency cho các route cần đăng nhập.
    - Nếu có session_id hợp lệ, trả về user tương ứng (bảo toàn cô lập đa người dùng).
    - Ở chế độ demo (AUTH_MODE=demo), nếu chưa có cookie hoặc phiên không tìm thấy, trả về demo user mặc định.
    - Ở chế độ google, không có session_id trả về None (kích hoạt 401).
    """
    if session_id:
        user = get_session_user(session_id)
        if user:
            return user
    if is_demo_mode():
        return get_or_create_demo_user()
    return None


def require_user(user=Depends(get_current_user)):
    """Dependency bắt buộc đăng nhập; trả 401 JSON nếu chưa đăng nhập hoặc phiên hết hạn."""
    from fastapi import HTTPException, status
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "unauthenticated", "message": "Vui lòng đăng nhập để tiếp tục."},
        )
    return user


# ---------------------------------------------------------------------------
# CSRF check for POST requests
# ---------------------------------------------------------------------------

def _check_csrf(request: Request) -> None:
    """
    Kiểm tra CSRF đơn giản cho các POST mutation:
    - Header X-Requested-With phải có mặt.
    - Origin phải khớp APP_BASE_URL (hoặc không có Origin từ same-origin).
    """
    from fastapi import HTTPException, status

    xrw = request.headers.get("X-Requested-With", "")
    if not xrw:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "csrf", "message": "Thiếu header X-Requested-With."},
        )
    origin = request.headers.get("Origin", "")
    base = get_app_base_url()
    if origin and origin.rstrip("/") != base:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "csrf", "message": "Origin không hợp lệ."},
        )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

_LOGIN_SERVICE_SCOPE_MAP = {
    "gmail_read": GMAIL_READONLY_SCOPE,
    "gmail_draft": GMAIL_COMPOSE_SCOPE,
    "gmail_send": GMAIL_SEND_SCOPE,
    "calendar": CALENDAR_EVENTS_SCOPE,
    "sheets": SHEETS_SCOPE,
    "drive": DRIVE_READONLY_SCOPE,
}


@router.get("/google/login")
def google_login(services: str = ""):
    """
    Chuyển hướng người dùng tới Google OAuth consent screen.
    Hỗ trợ ?services=gmail_read,calendar,sheets,drive... để cấp quyền chọn lọc ngay lúc đăng nhập.
    """
    if is_demo_mode():
        base = get_app_base_url()
        return RedirectResponse(url=f"{base}/", status_code=302)

    client_file = get_web_client_file()
    if not client_file.exists():
        logger.exception("GOOGLE_WEB_CLIENT_FILE không tồn tại tại %s — Google login không khả dụng.", client_file, exc_info=False)
        base = get_app_base_url()
        return RedirectResponse(url=f"{base}/?error=no_client_config", status_code=302)

    try:
        from google_auth_oauthlib.flow import Flow

        nonce = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)
        base = get_app_base_url()
        redirect_uri = f"{base}/auth/google/callback"

        selected_scopes = []
        if services:
            for key in services.split(","):
                sc = _LOGIN_SERVICE_SCOPE_MAP.get(key.strip().lower())
                if sc and sc not in selected_scopes:
                    selected_scopes.append(sc)

        login_scopes = list(IDENTITY_SCOPES) + selected_scopes

        flow = Flow.from_client_secrets_file(
            str(client_file),
            scopes=login_scopes,
            redirect_uri=redirect_uri,
        )

        auth_url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true" if selected_scopes else "false",
            state=state,
            nonce=nonce,
            prompt="select_account consent" if selected_scopes else "select_account",
        )

        # Lấy đúng code_verifier mà flow đã sinh lúc tạo authorization URL
        code_verifier = getattr(flow, "code_verifier", None)
        if not isinstance(code_verifier, str) or not code_verifier:
            code_verifier = secrets.token_urlsafe(64)
            flow.code_verifier = code_verifier

        save_state(state=state, nonce=nonce, code_verifier=code_verifier, purpose="login")
        return RedirectResponse(url=auth_url, status_code=302)
    except Exception as exc:
        sanitized = _sanitize_oauth_log(str(exc))
        logger.exception("Lỗi khi tạo URL đăng nhập Google [%s]: %s", type(exc).__name__, sanitized, exc_info=False)
        base = get_app_base_url()
        return RedirectResponse(url=f"{base}/?error=login_failed", status_code=302)


def _build_gmail_auth_url(user: dict, extra_scope: str, purpose: str) -> tuple[Optional[str], Optional[str]]:
    """
    Tạo URL cấp quyền bổ sung Gmail (Incremental Authorization) cho user.
    Trả về (auth_url, error_code).
    """
    if is_demo_mode():
        return None, "demo_mode_no_gmail"

    client_file = get_web_client_file()
    if not client_file.exists():
        logger.exception("GOOGLE_WEB_CLIENT_FILE không tồn tại tại %s — Gmail auth không khả dụng.", client_file, exc_info=False)
        return None, "no_client_config"

    base = get_app_base_url()
    try:
        from google_auth_oauthlib.flow import Flow

        nonce = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)
        redirect_uri = f"{base}/auth/google/callback"
        connect_scopes = list(IDENTITY_SCOPES) + [extra_scope]

        flow = Flow.from_client_secrets_file(
            str(client_file),
            scopes=connect_scopes,
            redirect_uri=redirect_uri,
        )

        auth_url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            state=state,
            nonce=nonce,
            login_hint=user.get("email"),
        )

        code_verifier = getattr(flow, "code_verifier", None)
        if not isinstance(code_verifier, str) or not code_verifier:
            code_verifier = secrets.token_urlsafe(64)
            flow.code_verifier = code_verifier

        save_state(
            state=state,
            nonce=nonce,
            code_verifier=code_verifier,
            purpose=purpose,
            user_id=user["id"],
        )
        return auth_url, None
    except Exception as exc:
        sanitized = _sanitize_oauth_log(str(exc))
        logger.exception("Lỗi khi tạo URL Gmail (%s) [%s]: %s", purpose, type(exc).__name__, sanitized, exc_info=False)
        return None, "connect_failed"


# Bảng ánh xạ purpose -> (scope bắt buộc, mã lỗi khi thiếu scope, query param khi thành công)
_WORKSPACE_PURPOSES = {
    "connect_gmail": (GMAIL_READONLY_SCOPE, "scope_changed", "gmail_connected=1"),
    "enable_send": (GMAIL_SEND_SCOPE, "send_scope_missing", "gmail_send_enabled=1"),
    "enable_drafts": (GMAIL_COMPOSE_SCOPE, "draft_scope_missing", "gmail_drafts_enabled=1"),
    "connect_calendar": (CALENDAR_EVENTS_SCOPE, "calendar_scope_missing", "calendar_connected=1"),
    "connect_sheets": (SHEETS_SCOPE, "sheets_scope_missing", "sheets_connected=1"),
    "connect_drive": (DRIVE_READONLY_SCOPE, "drive_scope_missing", "drive_connected=1"),
    "connect_workspace": (GMAIL_READONLY_SCOPE, "scope_changed", "workspace_connected=1"),
}


def _build_connect_gmail_url(user: dict) -> tuple[Optional[str], Optional[str]]:
    return _build_gmail_auth_url(user, GMAIL_READONLY_SCOPE, "connect_gmail")


def _build_enable_send_url(user: dict) -> tuple[Optional[str], Optional[str]]:
    return _build_gmail_auth_url(user, GMAIL_SEND_SCOPE, "enable_send")


def _build_enable_drafts_url(user: dict) -> tuple[Optional[str], Optional[str]]:
    return _build_gmail_auth_url(user, GMAIL_COMPOSE_SCOPE, "enable_drafts")


def _build_connect_calendar_url(user: dict) -> tuple[Optional[str], Optional[str]]:
    return _build_gmail_auth_url(user, CALENDAR_EVENTS_SCOPE, "connect_calendar")


def _build_connect_sheets_url(user: dict) -> tuple[Optional[str], Optional[str]]:
    return _build_gmail_auth_url(user, SHEETS_SCOPE, "connect_sheets")


@router.get("/google/connect-gmail")
def connect_gmail(user=Depends(require_user)):
    """
    Tạo URL cấp quyền bổ sung (Incremental Authorization) để đọc Gmail (GET redirect).
    """
    base = get_app_base_url()
    auth_url, err = _build_connect_gmail_url(user)
    if err:
        return RedirectResponse(url=f"{base}/?error={err}", status_code=302)
    return RedirectResponse(url=auth_url, status_code=302)


@router.post("/google/connect-gmail")
def connect_gmail_post(request: Request, user=Depends(require_user)):
    """
    Tạo URL cấp quyền bổ sung Gmail qua POST (yêu cầu CSRF) và trả về JSON {auth_url}.
    """
    _check_csrf(request)
    auth_url, err = _build_connect_gmail_url(user)
    if err:
        status_code = 400 if err == "demo_mode_no_gmail" else 500
        return JSONResponse(content={"error": err}, status_code=status_code)
    return JSONResponse(content={"auth_url": auth_url})


@router.post("/google/enable-send")
def enable_send_post(request: Request, user=Depends(require_user)):
    """
    Tạo URL cấp quyền bổ sung gửi email (gmail.send) qua POST (chống CSRF) và trả về JSON {auth_url}.
    """
    _check_csrf(request)
    auth_url, err = _build_enable_send_url(user)
    if err:
        status_code = 400 if err == "demo_mode_no_gmail" else 500
        return JSONResponse(content={"error": err}, status_code=status_code)
    return JSONResponse(content={"auth_url": auth_url})


@router.post("/google/enable-drafts")
def enable_drafts_post(request: Request, user=Depends(require_user)):
    """Tạo URL cấp quyền tạo thư nháp Gmail (gmail.compose) qua POST (chống CSRF)."""
    _check_csrf(request)
    auth_url, err = _build_enable_drafts_url(user)
    if err:
        status_code = 400 if err == "demo_mode_no_gmail" else 500
        return JSONResponse(content={"error": err}, status_code=status_code)
    return JSONResponse(content={"auth_url": auth_url})


@router.post("/google/connect-calendar")
def connect_calendar_post(request: Request, user=Depends(require_user)):
    """Tạo URL cấp quyền Google Calendar (calendar.events) qua POST (chống CSRF)."""
    _check_csrf(request)
    auth_url, err = _build_connect_calendar_url(user)
    if err:
        status_code = 400 if err == "demo_mode_no_gmail" else 500
        return JSONResponse(content={"error": err}, status_code=status_code)
    return JSONResponse(content={"auth_url": auth_url})


@router.post("/google/connect-sheets")
def connect_sheets_post(request: Request, user=Depends(require_user)):
    """Tạo URL cấp quyền Google Sheets (spreadsheets) qua POST (chống CSRF)."""
    _check_csrf(request)
    auth_url, err = _build_connect_sheets_url(user)
    if err:
        status_code = 400 if err == "demo_mode_no_gmail" else 500
        return JSONResponse(content={"error": err}, status_code=status_code)
    return JSONResponse(content={"auth_url": auth_url})


@router.post("/google/connect-drive")
def connect_drive_post(request: Request, user=Depends(require_user)):
    """Tạo URL cấp quyền đọc metadata Google Drive (tìm file & Shared with me) qua POST (chống CSRF)."""
    _check_csrf(request)
    auth_url, err = _build_gmail_auth_url(user, DRIVE_READONLY_SCOPE, "connect_drive")
    if err:
        status_code = 400 if err == "demo_mode_no_gmail" else 500
        return JSONResponse(content={"error": err}, status_code=status_code)
    return JSONResponse(content={"auth_url": auth_url})


@router.post("/google/connect-workspace")
def connect_workspace_all_post(request: Request, user=Depends(require_user)):
    """Cấp quyền gộp 1 lần cho toàn bộ Google Workspace (Gmail đọc/nháp/gửi, Calendar, Sheets, Drive)."""
    _check_csrf(request)
    if is_demo_mode():
        return JSONResponse(content={"error": "demo_mode_no_gmail"}, status_code=400)
    client_file = get_web_client_file()
    if not client_file.exists():
        return JSONResponse(content={"error": "no_client_config"}, status_code=500)
    try:
        from google_auth_oauthlib.flow import Flow
        base = get_app_base_url()
        redirect_uri = f"{base}/auth/google/callback"
        flow = Flow.from_client_secrets_file(
            str(client_file),
            scopes=list(IDENTITY_SCOPES) + list(ALL_WORKSPACE_SCOPES),
            redirect_uri=redirect_uri,
        )
        nonce = secrets.token_urlsafe(16)
        auth_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            login_hint=user.get("email"),
            nonce=nonce,
        )
        code_verifier = getattr(flow, "code_verifier", None)
        save_state(
            state=state,
            nonce=nonce,
            code_verifier=code_verifier,
            purpose="connect_workspace",
            user_id=user.get("id"),
        )
        return JSONResponse(content={"auth_url": auth_url})
    except Exception as exc:
        sanitized = _sanitize_oauth_log(str(exc))
        logger.exception("Lỗi tạo URL connect_workspace [%s]: %s", type(exc).__name__, sanitized, exc_info=False)
        return JSONResponse(content={"error": "connect_failed"}, status_code=500)


@router.get("/google/callback")
def google_callback(
    request: Request,
    state: str = "",
    code: str = "",
    session_id: Optional[str] = Cookie(default=None, alias=COOKIE_NAME),
):
    """
    Callback từ Google sau khi người dùng đồng ý:
    - purpose == 'login': Xác thực danh tính, tạo session, chuyển hướng về trang chủ.
    - purpose == 'connect_gmail': Cấp quyền Gmail cho tài khoản hiện tại, lưu token vào DB.
    """
    base = get_app_base_url()
    if is_demo_mode():
        return RedirectResponse(url=f"{base}/", status_code=302)

    secure = base.startswith("https")
    session_days = get_session_days()

    # 1. Kiểm tra state (xóa ngay lập tức, dùng một lần)
    state_data, state_status = consume_state_with_status(state)
    if state_status == "state_invalid":
        logger.exception("OAuth callback thất bại [state_invalid]: state không hợp lệ hoặc đã dùng.", exc_info=False)
        return RedirectResponse(url=f"{base}/?error=state_invalid", status_code=302)
    elif state_status == "state_expired":
        logger.exception("OAuth callback thất bại [state_expired]: state đã hết hạn.", exc_info=False)
        return RedirectResponse(url=f"{base}/?error=state_expired", status_code=302)

    if not code:
        logger.exception("OAuth callback thất bại [code_missing]: thiếu authorization code.", exc_info=False)
        return RedirectResponse(url=f"{base}/?error=code_missing", status_code=302)

    client_file = get_web_client_file()
    if not client_file.exists():
        logger.exception("OAuth callback thất bại [no_client_config]: không tìm thấy client file.", exc_info=False)
        return RedirectResponse(url=f"{base}/?error=no_client_config", status_code=302)

    code_verifier = state_data["code_verifier"]
    purpose = state_data.get("purpose", "login")

    try:
        from google_auth_oauthlib.flow import Flow
        import google.oauth2.id_token
        from google.auth.transport import requests as google_requests
        import json as _json

        redirect_uri = f"{base}/auth/google/callback"
        flow_scopes = list(IDENTITY_SCOPES)
        if purpose == "connect_workspace":
            flow_scopes.extend(ALL_WORKSPACE_SCOPES)
        elif purpose in _WORKSPACE_PURPOSES:
            flow_scopes.append(_WORKSPACE_PURPOSES[purpose][0])

        flow = Flow.from_client_secrets_file(
            str(client_file),
            scopes=flow_scopes,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
            autogenerate_code_verifier=False,
            state=state,
        )

        client_config = _json.loads(client_file.read_text(encoding="utf-8"))
        client_id = (
            client_config.get("web", {}).get("client_id")
            or client_config.get("installed", {}).get("client_id")
            or ""
        )

        # 2. Đổi code lấy token với code_verifier
        # Cho phép Google trả về tập scope mở rộng khi dùng include_granted_scopes="true"
        # (chúng ta đã tự kiểm tra scope bắt buộc ngay ở bước sau).
        os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
        try:
            flow.fetch_token(code=code, code_verifier=code_verifier)
        except Exception as exc:
            sanitized = _sanitize_oauth_log(str(exc), code)
            logger.exception("OAuth callback thất bại [token_exchange_failed]: %s - %s", type(exc).__name__, sanitized, exc_info=False)
            return RedirectResponse(url=f"{base}/?error=token_exchange_failed", status_code=302)

        credentials = flow.credentials
        id_token_str = credentials.id_token

        # Kiểm tra scope nếu bị thay đổi (chỉ khi scopes là danh sách cụ thể)
        scopes_granted = getattr(credentials, "scopes", None)
        if isinstance(scopes_granted, (list, tuple, set)) and scopes_granted:
            if purpose in _WORKSPACE_PURPOSES:
                req_scope, err_code, _ = _WORKSPACE_PURPOSES[purpose]
                if req_scope not in scopes_granted:
                    logger.exception("OAuth callback thất bại [%s]: thiếu quyền %s.", err_code, req_scope, exc_info=False)
                    return RedirectResponse(url=f"{base}/?error={err_code}", status_code=302)
            else:
                if not set(IDENTITY_SCOPES).issubset(set(scopes_granted)):
                    logger.exception("OAuth callback thất bại [scope_changed]: scopes cấp không đủ.", exc_info=False)
                    return RedirectResponse(url=f"{base}/?error=scope_changed", status_code=302)

        # 3. Xác minh id_token
        try:
            http_request = google_requests.Request()
            id_info = google.oauth2.id_token.verify_oauth2_token(
                id_token_str,
                http_request,
                audience=client_id,
            )
        except Exception as exc:
            sanitized = _sanitize_oauth_log(str(exc), code)
            logger.exception("OAuth callback thất bại [id_token_invalid]: %s - %s", type(exc).__name__, sanitized, exc_info=False)
            return RedirectResponse(url=f"{base}/?error=id_token_invalid", status_code=302)

        # Xác minh nonce
        if id_info.get("nonce") != state_data["nonce"]:
            logger.exception("OAuth callback thất bại [nonce_mismatch]: nonce không khớp.", exc_info=False)
            return RedirectResponse(url=f"{base}/?error=nonce_mismatch", status_code=302)

        email_addr = id_info.get("email", "").lower().strip()
        google_sub = id_info.get("sub", "")
        name = id_info.get("name", email_addr)
        picture = id_info.get("picture")

        # Phân nhánh theo purpose
        if purpose in _WORKSPACE_PURPOSES:
            required_scope, scope_err, success_param = _WORKSPACE_PURPOSES[purpose]

            # 1. Kiểm tra phiên đăng nhập hiện tại từ cookie phải khớp user_id trong state
            current_session_user = get_session_user(session_id) if session_id else None
            state_user_id = state_data.get("user_id")
            if not current_session_user or current_session_user["id"] != state_user_id:
                logger.warning("OAuth callback thất bại [session_mismatch]: phiên đăng nhập hiện tại không khớp user_id trong state.")
                return RedirectResponse(url=f"{base}/?error=session_mismatch", status_code=302)

            # 2. Kiểm tra scope bắt buộc
            granted_list = (
                list(scopes_granted)
                if isinstance(scopes_granted, (list, tuple, set))
                else (scopes_granted.split() if isinstance(scopes_granted, str) else [])
            )
            if granted_list and required_scope not in granted_list:
                logger.warning("OAuth callback thất bại [%s]: thiếu quyền %s.", scope_err, required_scope)
                return RedirectResponse(url=f"{base}/?error={scope_err}", status_code=302)

            # 3. Kiểm tra email kết nối phải khớp với email của user đang đăng nhập
            if current_session_user["email"].lower().strip() != email_addr:
                logger.warning("OAuth callback thất bại [email_mismatch]: email kết nối không khớp với tài khoản hiện tại.")
                return RedirectResponse(url=f"{base}/?error=email_mismatch", status_code=302)

            init_auth_tables()
            # Gộp scope cũ (nếu có) để bảo toàn incremental authorization
            existing_token = get_user_google_token(current_session_user["id"])
            existing_scopes = existing_token.get("scopes", "").split() if existing_token else []
            merged_scopes: list[str] = []
            for s in existing_scopes + (granted_list or flow_scopes):
                if s and s not in merged_scopes:
                    merged_scopes.append(s)
            scopes_str = " ".join(merged_scopes)
            expiry_str = credentials.expiry.replace(tzinfo=timezone.utc).isoformat() if getattr(credentials, "expiry", None) else None

            # 4. Lưu token mã hóa vào DB (TUYỆT ĐỐI KHÔNG lưu client_secret)
            try:
                upsert_user_google_token(
                    user_id=current_session_user["id"],
                    access_token=credentials.token or "",
                    refresh_token=getattr(credentials, "refresh_token", None),
                    token_uri=getattr(credentials, "token_uri", "https://oauth2.googleapis.com/token"),
                    client_id=client_id,
                    scopes=scopes_str,
                    expiry=expiry_str,
                )
                logger.info("Cập nhật quyền Gmail (%s) thành công cho user_id=%s.", purpose, current_session_user["id"])
                return RedirectResponse(url=f"{base}/?{success_param}", status_code=302)
            except Exception as token_err:
                sanitized = _sanitize_oauth_log(str(token_err))
                logger.exception("Lỗi khi lưu token mã hóa [%s]: %s", type(token_err).__name__, sanitized, exc_info=False)
                return RedirectResponse(url=f"{base}/?error=token_storage_error", status_code=302)

        # 4. Kiểm tra ALLOWED_EMAILS (cho login)
        allowed = get_allowed_emails()
        if allowed and email_addr not in allowed:
            logger.exception("OAuth callback thất bại [email_not_allowed]: email không trong danh sách cho phép.", exc_info=False)
            return RedirectResponse(url=f"{base}/?error=email_not_allowed", status_code=302)

        if not google_sub or not email_addr:
            logger.exception("OAuth callback thất bại [id_token_invalid]: thiếu sub hoặc email.", exc_info=False)
            return RedirectResponse(url=f"{base}/?error=id_token_invalid", status_code=302)

        # 5. Upsert user và tạo phiên (cho login)
        init_auth_tables()
        user = upsert_user(google_sub=google_sub, email=email_addr, name=name, picture=picture)

        # Nếu người dùng đã tick kết nối các dịch vụ Google Workspace ngay lúc đăng nhập -> lưu token mã hóa luôn
        granted_set = set(scopes_granted) if isinstance(scopes_granted, (list, tuple, set)) else set()
        if credentials.token and granted_set.intersection(ALL_WORKSPACE_SCOPES):
            try:
                existing_tok = get_user_google_token(user["id"])
                existing_scopes = set((existing_tok.get("scopes") or "").split()) if existing_tok else set()
                merged_scopes = existing_scopes | granted_set
                expiry_str = None
                if getattr(credentials, "expiry", None):
                    exp_dt = credentials.expiry
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    expiry_str = exp_dt.isoformat()
                upsert_user_google_token(
                    user_id=user["id"],
                    access_token=credentials.token or "",
                    refresh_token=getattr(credentials, "refresh_token", None),
                    token_uri=getattr(credentials, "token_uri", "https://oauth2.googleapis.com/token"),
                    client_id=client_id,
                    scopes=" ".join(sorted(merged_scopes)),
                    expiry=expiry_str,
                )
            except Exception as tok_err:
                logger.warning("Không thể lưu Workspace token lúc đăng nhập: %s", _sanitize_oauth_log(str(tok_err)))

        token = create_session(user_id=user["id"], session_days=session_days)

        redirect_response = RedirectResponse(url=base, status_code=302)
        _set_session_cookie(redirect_response, token, session_days, secure)
        return redirect_response

    except Exception as exc:
        sanitized = _sanitize_oauth_log(str(exc), code)
        logger.exception("OAuth callback thất bại [auth_failed]: %s - %s", type(exc).__name__, sanitized, exc_info=False)
        return RedirectResponse(url=f"{base}/?error=auth_failed", status_code=302)


@router.post("/google/disconnect-gmail")
def disconnect_gmail(request: Request, user=Depends(require_user)):
    """
    Ngắt kết nối Gmail:
    1. Thu hồi token tại Google qua https://oauth2.googleapis.com/revoke
    2. Xóa dòng lưu trữ token trong DB SQLite.
    """
    _check_csrf(request)
    if is_demo_mode():
        return JSONResponse(
            content={"success": False, "error": "demo_mode_no_gmail", "message": "Chế độ demo không hỗ trợ kết nối Gmail."},
            status_code=400,
        )
    token_row = get_user_google_token(user["id"])
    if token_row:
        token_to_revoke = token_row.get("refresh_token") or token_row.get("access_token")
        if token_to_revoke:
            try:
                import httpx
                with httpx.Client(timeout=5.0) as http_client:
                    resp = http_client.post(
                        "https://oauth2.googleapis.com/revoke",
                        params={"token": token_to_revoke},
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
                    if resp.status_code == 200:
                        logger.info("Đã thu hồi token Google thành công cho user_id=%s.", user["id"])
                    else:
                        logger.warning("Google revoke trả về status %s cho user_id=%s.", resp.status_code, user["id"])
            except Exception as exc:
                logger.warning("Không thể gửi yêu cầu thu hồi token tới Google: %s", type(exc).__name__)

    delete_user_google_token(user["id"])
    return JSONResponse(content={"success": True, "message": "Đã ngắt kết nối Gmail thành công."})


@router.get("/me")
def me(
    response: Response,
    session_id: Optional[str] = Cookie(default=None, alias=COOKIE_NAME),
    user=Depends(require_user),
):
    """
    Trả về thông tin user đang đăng nhập và trạng thái kết nối Gmail, hoặc 401 nếu chưa đăng nhập.
    Ở chế độ demo:
    - Tự động đặt cookie session cho user demo nếu chưa có session hợp lệ.
    - Ép gmail_connected=False.
    - Trả demo_mode=True.
    """
    demo = is_demo_mode()
    if demo:
        if not session_id or not get_session_user(session_id):
            session_days = get_session_days()
            token = create_session(user_id=user["id"], session_days=session_days)
            secure = get_app_base_url().startswith("https")
            _set_session_cookie(response, token, session_days, secure=secure)
        return {
            "id": user["id"],
            "email": user["email"],
            "name": user["name"],
            "picture": user.get("picture"),
            "gmail_connected": False,
            "gmail": {
                "connected": False,
                "email": None,
                "status": "not_connected",
                "can_read": False,
                "can_send": False,
                "can_draft": False,
            },
            "workspace": {
                "calendar_connected": False,
                "sheets_connected": False,
                "gmail_can_draft": False,
                "providers": {
                    "email": "mock",
                    "calendar": "mock",
                    "sheets": "mock",
                },
            },
            "demo_mode": True,
        }

    token_row = get_user_google_token(user["id"])
    gmail_status = "not_connected"
    gmail_connected = False
    gmail_email = None
    can_read = False
    can_send = False
    can_draft = False
    calendar_connected = False
    sheets_connected = False
    drive_connected = False
    if token_row and token_row.get("access_token"):
        gmail_email = user.get("email")
        expiry_raw = token_row.get("expiry")
        is_expired = False
        if expiry_raw:
            try:
                exp_dt = datetime.fromisoformat(expiry_raw)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) > exp_dt and not token_row.get("refresh_token"):
                    is_expired = True
            except Exception:
                pass
        if is_expired:
            gmail_status = "expired"
            gmail_connected = False
        else:
            gmail_status = "connected"
            gmail_connected = True
            granted_scopes = set((token_row.get("scopes") or "").split())
            can_read = GMAIL_READONLY_SCOPE in granted_scopes
            can_send = GMAIL_SEND_SCOPE in granted_scopes
            can_draft = GMAIL_COMPOSE_SCOPE in granted_scopes
            calendar_connected = CALENDAR_EVENTS_SCOPE in granted_scopes
            sheets_connected = SHEETS_SCOPE in granted_scopes
            drive_connected = DRIVE_READONLY_SCOPE in granted_scopes

    return {
        "id": user["id"],
        "email": user["email"],
        "name": user["name"],
        "picture": user.get("picture"),
        "gmail_connected": gmail_connected,
        "gmail": {
            "connected": gmail_connected,
            "email": gmail_email,
            "status": gmail_status,
            "can_read": can_read,
            "can_send": can_send,
            "can_draft": can_draft,
        },
        "workspace": {
            "calendar_connected": calendar_connected,
            "sheets_connected": sheets_connected,
            "drive_connected": drive_connected,
            "gmail_can_draft": can_draft,
            "providers": {
                "email": os.getenv("EMAIL_PROVIDER", "mock").strip().lower() or "mock",
                "calendar": os.getenv("CALENDAR_PROVIDER", "mock").strip().lower() or "mock",
                "sheets": os.getenv("SHEETS_PROVIDER", "mock").strip().lower() or "mock",
                "drive": os.getenv("DRIVE_PROVIDER", os.getenv("SHEETS_PROVIDER", "mock")).strip().lower() or "mock",
            },
        },
        "demo_mode": False,
    }


@router.post("/logout")
def logout(request: Request, session_id: Optional[str] = Cookie(default=None, alias=COOKIE_NAME)):
    """Xóa phiên phía server và xóa cookie. Yêu cầu header X-Requested-With."""
    _check_csrf(request)
    base = get_app_base_url()
    secure = base.startswith("https")

    if session_id:
        try:
            delete_session(session_id)
        except Exception:
            logger.exception("Lỗi khi xóa phiên (chi tiết ẩn)")

    response = JSONResponse(content={"success": True, "message": "Đã đăng xuất thành công."})
    _clear_session_cookie(response, secure)
    return response
