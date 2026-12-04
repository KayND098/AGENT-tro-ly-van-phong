"""
backend/app/agent/chat_store.py
Lưu trữ bền vững các cuộc trò chuyện (conversations) và tin nhắn (chat_messages) vào SQLite.
- Cô lập dữ liệu tuyệt đối theo user_id (người khác truy cập -> None / 404).
- Tự động đặt tiêu đề cuộc trò chuyện từ tin nhắn đầu tiên của người dùng.
- Tự động nạp trạng thái sống mới nhất của pending_action khi tải lại tin nhắn.
"""
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..confirm.service import ActionNotFoundError, ConfirmService, confirm_service
from ..db import get_connection, init_db

DEFAULT_CONVERSATION_TITLE = "Cuộc trò chuyện mới"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_title_from_text(text: str, max_len: int = 56) -> str:
    clean = " ".join((text or "").strip().split())
    if not clean:
        return DEFAULT_CONVERSATION_TITLE
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def create_conversation(
    user_id: int,
    title: Optional[str] = None,
    conversation_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    init_db(db_path)
    conv_id = conversation_id or str(uuid.uuid4())
    clean_title = (title or "").strip()[:120] or DEFAULT_CONVERSATION_TITLE
    now = _now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO conversations (id, user_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conv_id, user_id, clean_title, now, now),
        )
        conn.commit()
    return {
        "id": conv_id,
        "user_id": user_id,
        "title": clean_title,
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
    }


def list_conversations(
    user_id: int,
    limit: int = 50,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    init_db(db_path)
    safe_limit = max(1, min(int(limit), 200))
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.user_id, c.title, c.created_at, c.updated_at,
                   COUNT(m.id) AS message_count
            FROM conversations c
            LEFT JOIN chat_messages m ON m.conversation_id = c.id
            WHERE c.user_id = ?
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            LIMIT ?
            """,
            (user_id, safe_limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_conversation(
    conversation_id: str,
    user_id: int,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, user_id, title, created_at, updated_at
            FROM conversations
            WHERE id = ? AND user_id = ?
            """,
            (conversation_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def rename_conversation(
    conversation_id: str,
    user_id: int,
    title: str,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    clean_title = " ".join((title or "").strip().split())[:120]
    if not clean_title:
        raise ValueError("Tiêu đề cuộc trò chuyện không được để trống.")
    init_db(db_path)
    now = _now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE conversations
            SET title = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (clean_title, now, conversation_id, user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT id, user_id, title, created_at, updated_at FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def delete_conversation(
    conversation_id: str,
    user_id: int,
    db_path: Optional[str] = None,
) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        if not row:
            return False
        conn.execute(
            "DELETE FROM chat_messages WHERE conversation_id = ? AND user_id = ?",
            (conversation_id, user_id),
        )
        conn.execute(
            "DELETE FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        )
        conn.commit()
    return True


def append_message(
    conversation_id: str,
    user_id: int,
    role: str,
    content: str,
    msg_type: Optional[str] = None,
    tool_name: Optional[str] = None,
    risk_level: Optional[str] = None,
    result: Optional[Any] = None,
    pending_action_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    init_db(db_path)
    msg_id = str(uuid.uuid4())
    now = _now_iso()
    result_json = json.dumps(result, ensure_ascii=False) if result is not None else None

    with get_connection(db_path) as conn:
        conv = conn.execute(
            "SELECT id, title FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        if not conv:
            raise KeyError(f"Không tìm thấy cuộc trò chuyện '{conversation_id}'.")

        conn.execute(
            """
            INSERT INTO chat_messages (
                id, conversation_id, user_id, role, content, msg_type,
                tool_name, risk_level, result, pending_action_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                conversation_id,
                user_id,
                role,
                content,
                msg_type,
                tool_name,
                risk_level,
                result_json,
                pending_action_id,
                now,
            ),
        )

        # Tự đặt tiêu đề nếu còn tiêu đề mặc định và đây là tin nhắn đầu của user
        new_title = conv["title"]
        if role == "user" and conv["title"] == DEFAULT_CONVERSATION_TITLE:
            new_title = _make_title_from_text(content)

        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (new_title, now, conversation_id, user_id),
        )
        conn.commit()

    return {
        "id": msg_id,
        "conversation_id": conversation_id,
        "conversation_title": new_title,
        "role": role,
        "content": content,
        "type": msg_type,
        "tool_name": tool_name,
        "risk_level": risk_level,
        "result": result,
        "pending_action_id": pending_action_id,
        "created_at": now,
    }


def list_messages(
    conversation_id: str,
    user_id: int,
    limit: int = 200,
    db_path: Optional[str] = None,
    confirm_svc: Optional[ConfirmService] = None,
) -> Optional[List[Dict[str, Any]]]:
    """
    Lấy danh sách tin nhắn của một cuộc trò chuyện thuộc user_id.
    Trả None nếu không tìm thấy hoặc thuộc người dùng khác (để API trả 404).
    """
    init_db(db_path)
    conv = get_conversation(conversation_id, user_id, db_path=db_path)
    if not conv:
        return None

    safe_limit = max(1, min(int(limit), 500))
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, conversation_id, role, content, msg_type, tool_name,
                   risk_level, result, pending_action_id, created_at
            FROM chat_messages
            WHERE conversation_id = ? AND user_id = ?
            ORDER BY created_at ASC, rowid ASC
            LIMIT ?
            """,
            (conversation_id, user_id, safe_limit),
        ).fetchall()

    svc = confirm_svc or (ConfirmService(db_path=db_path) if db_path else confirm_service)
    messages: List[Dict[str, Any]] = []
    for r in rows:
        parsed_result = None
        if r["result"]:
            try:
                parsed_result = json.loads(r["result"])
            except Exception:
                parsed_result = None

        pending_action = None
        if r["pending_action_id"]:
            try:
                pending_action = svc.get_action(r["pending_action_id"], user_id=user_id)
            except ActionNotFoundError:
                pending_action = None

        messages.append({
            "id": r["id"],
            "conversation_id": r["conversation_id"],
            "role": r["role"],
            "content": r["content"],
            "type": r["msg_type"],
            "tool_name": r["tool_name"],
            "risk_level": r["risk_level"],
            "result": parsed_result,
            "pending_action": pending_action,
            "created_at": r["created_at"],
        })
    return messages
