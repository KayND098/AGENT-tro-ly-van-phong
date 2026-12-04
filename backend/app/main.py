from fastapi import FastAPI, HTTPException, status, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pathlib import Path
from typing import List, Dict, Any, Optional
import os
import sys
import logging

from .ui import HTML_PAGE

# Import modules để đảm bảo tool đã được đăng ký vào registry
from .db import init_db, get_connection
from .tools import email, calendar, sheets, docs, drive
from .tools.registry import registry
from .confirm.service import (
    confirm_service,
    ActionNotFoundError,
    ActionExpiredError,
    ActionAlreadyProcessedError,
    ValidationError,
)
from .agent.loop import agent_loop
from .agent import chat_store

# Auth & Documents
from .auth.db_auth import init_auth_tables
from .auth.router import router as auth_router, require_user, _check_csrf
from .auth.config import get_app_base_url, validate_demo_mode_or_raise
from .documents_router import router as documents_router

from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_demo_mode_or_raise()
    init_db()
    init_auth_tables()
    yield

app = FastAPI(
    title="Trợ Lý Văn Phòng AI - API",
    description="Backend điều khiển Agent Trợ lý Văn phòng với luồng phê duyệt an toàn (Human-in-the-loop)",
    version="1.6.4",
    lifespan=lifespan,
)

# Cấu hình CORS: chỉ cho phép APP_BASE_URL (không dùng wildcard khi có credentials)
_base_url = get_app_base_url()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[_base_url, "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Requested-With"],
)

# Mount routers
app.include_router(auth_router)
app.include_router(documents_router)


def _resolve_frontend_dist() -> Optional[Path]:
    """
    Tìm thư mục frontend/dist khi chạy chế độ Desktop App (SERVE_FRONTEND_DIST=1 hoặc FRONTEND_DIST_DIR).
    Trả về None nếu không bật hoặc chưa build frontend, đảm bảo tương thích ngược 100% với dev/test.
    """
    explicit = (os.environ.get("FRONTEND_DIST_DIR") or "").strip()
    if explicit:
        candidate = Path(explicit).resolve()
        return candidate if (candidate / "index.html").is_file() else None

    if (os.environ.get("SERVE_FRONTEND_DIST") or "").strip().lower() not in ("1", "true", "yes"):
        return None

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "frontend" / "dist"
        if (bundled / "index.html").is_file():
            return bundled

    repo_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    if (repo_dist / "index.html").is_file():
        return repo_dist
    return None


_FRONTEND_DIST = _resolve_frontend_dist()
if _FRONTEND_DIST is not None and (_FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_DIST / "assets")), name="frontend-assets")

# --- Request / Response Models ---

class ChatMessage(BaseModel):
    role: str = Field(..., description="user hoặc assistant hoặc system")
    content: str = Field(..., description="Nội dung tin nhắn")

class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    conversation_id: Optional[str] = Field(
        None,
        description="ID cuộc trò chuyện để lưu lịch sử bền vững (tự tạo mới nếu bỏ trống)",
    )

class CreateConversationRequest(BaseModel):
    title: Optional[str] = Field(None, description="Tiêu đề cuộc trò chuyện")

class RenameConversationRequest(BaseModel):
    title: str = Field(..., description="Tiêu đề mới của cuộc trò chuyện")

class ApproveRequest(BaseModel):
    edited_args: Optional[Dict[str, Any]] = Field(
        None,
        description="Tham số chỉnh sửa tùy chọn thay thế tham số gốc trước khi thực thi",
    )

class RejectRequest(BaseModel):
    reason: Optional[str] = Field(None, description="Lý do từ chối hoặc hủy bỏ")

# --- Endpoints ---

@app.get("/health")
def health_check():
    """Route công khai — không cần đăng nhập."""
    return {"status": "ok", "service": "office-assistant-backend"}

@app.get("/api")
def api_info():
    return {
        "service": "Trợ Lý Văn Phòng AI - Backend API",
        "status": "running",
        "docs_url": "/docs",
        "endpoints": {
            "chat": "POST /chat",
            "chat_clear": "POST /chat/clear",
            "chat_conversations": "GET /chat/conversations",
            "documents": "GET /documents",
            "documents_upload": "POST /documents/upload",
            "pending_actions": "GET /actions/pending",
            "approve_action": "POST /actions/{id}/approve",
            "reject_action": "POST /actions/{id}/reject",
            "audit_logs": "GET /audit",
            "health": "GET /health",
            "auth_login": "GET /auth/google/login",
            "auth_me": "GET /auth/me",
            "auth_logout": "POST /auth/logout",
        }
    }

@app.get("/", response_class=HTMLResponse)
def root_page():
    """
    Khi chạy chế độ Desktop App (SERVE_FRONTEND_DIST=1 / FRONTEND_DIST_DIR),
    trả về giao diện React SPA đã build (frontend/dist/index.html).
    Ngược lại trả về trang HTML tĩnh cũ để tương thích ngược.
    """
    dist_dir = _resolve_frontend_dist()
    if dist_dir is not None and (dist_dir / "index.html").is_file():
        return FileResponse(str(dist_dir / "index.html"))
    return HTMLResponse(content=HTML_PAGE)


@app.get("/ui", response_class=HTMLResponse)
@app.get("/ui/", response_class=HTMLResponse)
def ui_page():
    """Giao diện chat tĩnh (server-side HTML cũ) giữ lại để tương thích ngược."""
    return HTMLResponse(content=HTML_PAGE)


def _extract_user(user: Any) -> Optional[Dict[str, Any]]:
    if isinstance(user, dict):
        return user
    if hasattr(user, "id"):
        return {"id": getattr(user, "id"), "email": getattr(user, "email", "")}
    return None

def _extract_user_id(user: Any) -> Optional[int]:
    u = _extract_user(user)
    return u["id"] if u and "id" in u else None


@app.post("/chat")
def chat(request: ChatRequest, _user=Depends(require_user), req: Request = None):
    """
    Tiếp nhận tin nhắn, kích hoạt vòng lặp agent và lưu bền vững vào SQLite theo user_id.
    Yêu cầu: đã đăng nhập (cookie) + header X-Requested-With.
    """
    if req is not None:
        _check_csrf(req)
    user_info = _extract_user(_user)
    user_id = _extract_user_id(_user)
    raw_messages = [{"role": m.role, "content": m.content} for m in request.messages]

    conv_id: Optional[str] = request.conversation_id
    conv_title: Optional[str] = None
    if user_id is not None:
        if conv_id:
            existing = chat_store.get_conversation(conv_id, user_id=user_id)
            if not existing:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Không tìm thấy cuộc trò chuyện.",
                )
            conv_title = existing["title"]
        else:
            created = chat_store.create_conversation(user_id=user_id)
            conv_id = created["id"]
            conv_title = created["title"]

    last_user_text = ""
    for m in reversed(raw_messages):
        if m.get("role") == "user" and m.get("content", "").strip():
            last_user_text = m["content"].strip()
            break

    try:
        response = agent_loop.run(messages=raw_messages, user=user_info, conversation_id=conv_id)
    except Exception as exc:
        logger.exception("Unexpected error in agent_loop.run")
        response = {
            "type": "error",
            "content": f"Lỗi hệ thống: {str(exc)}. Vui lòng thử lại hoặc liên hệ quản trị viên.",
            "pending_action": None,
        }

    if user_id is not None and conv_id is not None:
        try:
            if last_user_text:
                saved_u = chat_store.append_message(
                    conversation_id=conv_id,
                    user_id=user_id,
                    role="user",
                    content=last_user_text,
                )
                conv_title = saved_u.get("conversation_title") or conv_title
            pending_act = response.get("pending_action")
            pending_id = pending_act.get("id") if isinstance(pending_act, dict) else None
            chat_store.append_message(
                conversation_id=conv_id,
                user_id=user_id,
                role="assistant",
                content=response.get("content") or "",
                msg_type=response.get("type"),
                tool_name=response.get("tool_name"),
                risk_level=response.get("risk_level"),
                result=response.get("result"),
                pending_action_id=pending_id,
            )
            response["conversation_id"] = conv_id
            response["conversation_title"] = conv_title
        except Exception:
            logger.exception("Không thể lưu lịch sử chat vào SQLite (tiếp tục trả phản hồi).")

    return response


@app.get("/chat/conversations")
def list_user_conversations(limit: int = 50, _user=Depends(require_user)):
    """Lấy danh sách các cuộc trò chuyện đã lưu của chính người dùng hiện tại."""
    user_id = _extract_user_id(_user)
    if user_id is None:
        return {"conversations": []}
    return {"conversations": chat_store.list_conversations(user_id=user_id, limit=limit)}


@app.post("/chat/conversations")
def create_user_conversation(
    request: Optional[CreateConversationRequest] = None,
    _user=Depends(require_user),
    req: Request = None,
):
    """Tạo một cuộc trò chuyện mới cho người dùng hiện tại."""
    if req is not None:
        _check_csrf(req)
    user_id = _extract_user_id(_user)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Vui lòng đăng nhập.")
    title = request.title if request else None
    conv = chat_store.create_conversation(user_id=user_id, title=title)
    return {"conversation": conv}


@app.get("/chat/conversations/{conversation_id}/messages")
def get_conversation_messages(conversation_id: str, limit: int = 200, _user=Depends(require_user)):
    """Lấy danh sách tin nhắn (kèm trạng thái mới nhất của pending_action) của cuộc trò chuyện."""
    user_id = _extract_user_id(_user)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Vui lòng đăng nhập.")
    conv = chat_store.get_conversation(conversation_id, user_id=user_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy cuộc trò chuyện.")
    msgs = chat_store.list_messages(conversation_id, user_id=user_id, limit=limit)
    return {"conversation": conv, "messages": msgs or []}


@app.patch("/chat/conversations/{conversation_id}")
def rename_user_conversation(
    conversation_id: str,
    request: RenameConversationRequest,
    _user=Depends(require_user),
    req: Request = None,
):
    """Đổi tên cuộc trò chuyện của chính người dùng hiện tại."""
    if req is not None:
        _check_csrf(req)
    user_id = _extract_user_id(_user)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Vui lòng đăng nhập.")
    try:
        updated = chat_store.rename_conversation(conversation_id, user_id=user_id, title=request.title)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy cuộc trò chuyện.")
    return {"conversation": updated}


@app.delete("/chat/conversations/{conversation_id}")
def delete_user_conversation(
    conversation_id: str,
    _user=Depends(require_user),
    req: Request = None,
):
    """Xóa cuộc trò chuyện và toàn bộ tin nhắn thuộc cuộc trò chuyện đó (chỉ chủ sở hữu)."""
    if req is not None:
        _check_csrf(req)
    user_id = _extract_user_id(_user)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Vui lòng đăng nhập.")
    deleted = chat_store.delete_conversation(conversation_id, user_id=user_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy cuộc trò chuyện.")
    agent_loop.clear_history(user_id=user_id, conversation_id=conversation_id)
    return {"success": True, "id": conversation_id}


@app.post("/chat/clear")
@app.post("/chat/new")
def clear_chat(_user=Depends(require_user), req: Request = None):
    """
    Xóa lịch sử hội thoại tạm trong bộ nhớ của người dùng hiện tại
    (không xóa các cuộc trò chuyện đã lưu bền vững trong SQLite).
    """
    if req is not None:
        _check_csrf(req)
    user_id = _extract_user_id(_user)
    if user_id is not None:
        agent_loop.clear_history(user_id=user_id)
    return {"success": True, "message": "Đã làm mới cuộc trò chuyện."}


@app.get("/actions/pending")
def list_pending(_user=Depends(require_user)):
    """Lấy danh sách các hành động đang chờ xác nhận của người dùng hiện tại."""
    user_id = _extract_user_id(_user)
    return {"actions": confirm_service.list_pending_actions(user_id=user_id)}


@app.get("/actions/{action_id}")
def get_action_detail(action_id: str, _user=Depends(require_user)):
    """Lấy chi tiết một pending action của người dùng hiện tại."""
    user_id = _extract_user_id(_user)
    try:
        action = confirm_service.get_action(action_id, user_id=user_id)
        return action
    except ActionNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.post("/actions/{action_id}/approve")
def approve_action(
    action_id: str,
    request: Optional[ApproveRequest] = None,
    _user=Depends(require_user),
    req: Request = None,
):
    """
    Duyệt hành động chờ.
    - Yêu cầu bảo vệ CSRF (X-Requested-With / Origin).
    - Chỉ chủ sở hữu mới có quyền duyệt.
    - Chống duyệt đúp (idempotency).
    - Hết hạn sau 10 phút.
    - Hỗ trợ tham số tùy chọn edited_args để ghi đè tham số gốc.
    """
    if req is not None:
        _check_csrf(req)
    user_id = _extract_user_id(_user)
    edited_args = request.edited_args if request else None
    try:
        result = confirm_service.approve_action(action_id=action_id, edited_args=edited_args, user_id=user_id)
        if result.get("status") == "FAILED":
            err_res = result.get("result") or {}
            err_code = err_res.get("error") or "execution_failed"
            err_msg = err_res.get("message") or "Thực thi hành động thất bại."
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "success": False,
                    "detail": {"error": err_code, "message": err_msg},
                    "action": result,
                },
            )
        return {"success": True, "action": result}
    except ActionNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ActionExpiredError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ActionAlreadyProcessedError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(e), "status": e.status, "result": e.result},
        )
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@app.post("/actions/{action_id}/reject")
def reject_action(
    action_id: str,
    request: Optional[RejectRequest] = None,
    _user=Depends(require_user),
    req: Request = None,
):
    """Hủy bỏ hoặc từ chối hành động chờ (chỉ chủ sở hữu, có kiểm tra CSRF)."""
    if req is not None:
        _check_csrf(req)
    user_id = _extract_user_id(_user)
    reason = request.reason if request else None
    try:
        result = confirm_service.reject_action(action_id=action_id, reason=reason, user_id=user_id)
        return {"success": True, "action": result}
    except ActionNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ActionAlreadyProcessedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@app.get("/audit")
def get_audit_logs(limit: int = 50, _user=Depends(require_user)):
    """Xem vết kiểm toán của người dùng hiện tại."""
    user_id = _extract_user_id(_user)
    with get_connection() as conn:
        cursor = conn.cursor()
        if user_id is not None:
            cursor.execute("SELECT * FROM audit_log WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit))
        else:
            cursor.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        rows = cursor.fetchall()
        return {"logs": [dict(r) for r in rows]}
