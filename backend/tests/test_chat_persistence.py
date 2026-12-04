"""
backend/tests/test_chat_persistence.py
Kiểm thử Tính năng 1: Lưu lịch sử trò chuyện bền vững (SQLite) + Danh sách hội thoại Sidebar.
Bao gồm: tự đặt tiêu đề, khôi phục trạng thái sống của pending_action, cô lập đa người dùng (404),
đổi tên/xóa, bảo vệ CSRF và tương thích ngược POST /chat.
"""
import os
import tempfile
import unittest
from fastapi import HTTPException
from starlette.requests import Request

from app.agent import chat_store
from app.confirm.service import confirm_service
from app.db import get_connection, init_db
from app.main import (
    ApproveRequest,
    ChatMessage,
    ChatRequest,
    CreateConversationRequest,
    RenameConversationRequest,
    approve_action,
    chat,
    clear_chat,
    create_user_conversation,
    delete_user_conversation,
    get_conversation_messages,
    list_user_conversations,
    rename_user_conversation,
)


def _make_req(method: str = "POST", headers: dict | None = None) -> Request:
    hdrs = headers if headers is not None else {"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost:5173"}
    scope = {
        "type": "http",
        "method": method,
        "path": "/chat/conversations",
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in hdrs.items()],
    }
    return Request(scope)


USER_A = {"id": 101, "email": "alice@company.com", "name": "Alice"}
USER_B = {"id": 202, "email": "bob@company.com", "name": "Bob"}


class TestChatPersistence(unittest.TestCase):
    def setUp(self):
        self.orig_env = {
            k: os.environ.get(k)
            for k in ("DATABASE_PATH", "LLM_PROVIDER", "EMAIL_PROVIDER", "AUTH_MODE", "APP_BASE_URL")
        }
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "chat_persist.db")
        os.environ["DATABASE_PATH"] = self.db_path
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["EMAIL_PROVIDER"] = "mock"
        os.environ["AUTH_MODE"] = "google"
        os.environ["APP_BASE_URL"] = "http://localhost:5173"

        init_db(self.db_path)
        self.orig_confirm_db = confirm_service.db_path
        confirm_service.db_path = self.db_path

    def tearDown(self):
        confirm_service.db_path = self.orig_confirm_db
        self.temp_dir.cleanup()
        for k, v in self.orig_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def test_1_create_append_auto_title_and_list_ordered(self):
        """Tự đặt tiêu đề từ tin nhắn đầu tiên và sắp xếp theo updated_at mới nhất."""
        c1 = chat_store.create_conversation(user_id=USER_A["id"], db_path=self.db_path)
        self.assertEqual(c1["title"], chat_store.DEFAULT_CONVERSATION_TITLE)

        saved = chat_store.append_message(
            conversation_id=c1["id"],
            user_id=USER_A["id"],
            role="user",
            content="Tìm giúp tôi quy định nghỉ phép năm 2026",
            db_path=self.db_path,
        )
        self.assertEqual(saved["conversation_title"], "Tìm giúp tôi quy định nghỉ phép năm 2026")

        c2 = chat_store.create_conversation(user_id=USER_A["id"], title="Hội thoại thứ 2", db_path=self.db_path)
        convs = chat_store.list_conversations(user_id=USER_A["id"], db_path=self.db_path)
        self.assertEqual(len(convs), 2)
        self.assertEqual(convs[0]["id"], c2["id"])
        self.assertEqual(convs[1]["message_count"], 1)

    def test_2_chat_persists_and_hydrates_live_pending_action_after_reload(self):
        """POST /chat lưu hội thoại vào SQLite; tải lại tin nhắn nạp trạng thái sống của pending_action."""
        req = ChatRequest(messages=[ChatMessage(role="user", content="gửi email cho Lan nội dung Báo cáo Q4")])
        res = chat(req, _user=USER_A, req=_make_req())

        self.assertEqual(res["type"], "confirm_required")
        conv_id = res["conversation_id"]
        self.assertTrue(conv_id)
        self.assertIn("gửi email cho Lan", res["conversation_title"])
        action_id = res["pending_action"]["id"]

        # Trước khi duyệt -> tải lại tin nhắn thấy PENDING
        loaded_before = get_conversation_messages(conv_id, _user=USER_A)
        self.assertEqual(len(loaded_before["messages"]), 2)
        self.assertEqual(loaded_before["messages"][0]["role"], "user")
        self.assertEqual(loaded_before["messages"][1]["pending_action"]["status"], "PENDING")

        # Duyệt thẻ xác nhận
        approve_action(action_id, ApproveRequest(), _user=USER_A, req=_make_req())

        # Sau khi F5 / tải lại tin nhắn -> trạng thái pending_action phải là APPROVED
        loaded_after = get_conversation_messages(conv_id, _user=USER_A)
        self.assertEqual(loaded_after["messages"][1]["pending_action"]["status"], "APPROVED")

    def test_3_multiuser_isolation_blocks_other_user_with_404(self):
        """Người dùng B không thể xem, sửa tên, xóa hoặc gửi tin vào hội thoại của A (trả 404)."""
        created = create_user_conversation(CreateConversationRequest(title="Bí mật của Alice"), _user=USER_A, req=_make_req())
        conv_a_id = created["conversation"]["id"]

        # B không thấy trong danh sách
        list_b = list_user_conversations(_user=USER_B)
        self.assertEqual(list_b["conversations"], [])

        # B đọc tin nhắn của A -> 404
        with self.assertRaises(HTTPException) as ctx1:
            get_conversation_messages(conv_a_id, _user=USER_B)
        self.assertEqual(ctx1.exception.status_code, 404)

        # B đổi tên hội thoại của A -> 404
        with self.assertRaises(HTTPException) as ctx2:
            rename_user_conversation(conv_a_id, RenameConversationRequest(title="Hacked"), _user=USER_B, req=_make_req("PATCH"))
        self.assertEqual(ctx2.exception.status_code, 404)

        # B xóa hội thoại của A -> 404
        with self.assertRaises(HTTPException) as ctx3:
            delete_user_conversation(conv_a_id, _user=USER_B, req=_make_req("DELETE"))
        self.assertEqual(ctx3.exception.status_code, 404)

        # B gửi tin nhắn vào conversation_id của A -> 404
        with self.assertRaises(HTTPException) as ctx4:
            chat(
                ChatRequest(messages=[ChatMessage(role="user", content="xen vào")], conversation_id=conv_a_id),
                _user=USER_B,
                req=_make_req(),
            )
        self.assertEqual(ctx4.exception.status_code, 404)

        # Hội thoại của A vẫn nguyên vẹn
        still_a = chat_store.get_conversation(conv_a_id, user_id=USER_A["id"], db_path=self.db_path)
        self.assertIsNotNone(still_a)
        self.assertEqual(still_a["title"], "Bí mật của Alice")

    def test_4_rename_and_delete_conversation_and_validate_empty_title(self):
        """Đổi tên hợp lệ, từ chối tên rỗng (422), xóa sạch cả conversation và chat_messages."""
        res = chat(
            ChatRequest(messages=[ChatMessage(role="user", content="xem lịch họp hôm nay")]),
            _user=USER_A,
            req=_make_req(),
        )
        conv_id = res["conversation_id"]

        # Đổi tên hợp lệ
        renamed = rename_user_conversation(conv_id, RenameConversationRequest(title="Lịch tuần này"), _user=USER_A, req=_make_req("PATCH"))
        self.assertEqual(renamed["conversation"]["title"], "Lịch tuần này")

        # Tên rỗng -> 422
        with self.assertRaises(HTTPException) as ctx_empty:
            rename_user_conversation(conv_id, RenameConversationRequest(title="   "), _user=USER_A, req=_make_req("PATCH"))
        self.assertEqual(ctx_empty.exception.status_code, 422)

        # Xóa -> xóa cả bảng conversations và chat_messages
        del_res = delete_user_conversation(conv_id, _user=USER_A, req=_make_req("DELETE"))
        self.assertTrue(del_res["success"])
        with get_connection(self.db_path) as conn:
            msg_count = conn.execute("SELECT COUNT(*) FROM chat_messages WHERE conversation_id = ?", (conv_id,)).fetchone()[0]
            conv_count = conn.execute("SELECT COUNT(*) FROM conversations WHERE id = ?", (conv_id,)).fetchone()[0]
        self.assertEqual(msg_count, 0)
        self.assertEqual(conv_count, 0)

    def test_5_csrf_enforced_on_conversation_mutations(self):
        """POST/PATCH/DELETE /chat/conversations thiếu X-Requested-With hoặc sai Origin bị 403."""
        bad_no_xrw = _make_req("POST", headers={})
        bad_origin = _make_req("PATCH", headers={"X-Requested-With": "XMLHttpRequest", "Origin": "https://evil.com"})

        with self.assertRaises(HTTPException) as c1:
            create_user_conversation(CreateConversationRequest(title="Test"), _user=USER_A, req=bad_no_xrw)
        self.assertEqual(c1.exception.status_code, 403)

        with self.assertRaises(HTTPException) as c2:
            rename_user_conversation("any-id", RenameConversationRequest(title="X"), _user=USER_A, req=bad_origin)
        self.assertEqual(c2.exception.status_code, 403)

        with self.assertRaises(HTTPException) as c3:
            delete_user_conversation("any-id", _user=USER_A, req=bad_no_xrw)
        self.assertEqual(c3.exception.status_code, 403)

    def test_6_clear_chat_preserves_saved_sqlite_conversations(self):
        """POST /chat/clear chỉ dọn lịch sử tạm trong RAM, giữ nguyên các hội thoại đã lưu ở SQLite."""
        res = chat(
            ChatRequest(messages=[ChatMessage(role="user", content="tìm tài liệu về nghỉ phép")]),
            _user=USER_A,
            req=_make_req(),
        )
        conv_id = res["conversation_id"]

        clear_chat(_user=USER_A, req=_make_req())

        listed = list_user_conversations(_user=USER_A)
        self.assertEqual(len(listed["conversations"]), 1)
        self.assertEqual(listed["conversations"][0]["id"], conv_id)

        # Kiểm tra kết quả RAG (result JSON) được giữ nguyên vẹn khi mở lại
        loaded = get_conversation_messages(conv_id, _user=USER_A)
        assistant_msg = loaded["messages"][1]
        self.assertEqual(assistant_msg["tool_name"], "search_documents")
        self.assertGreater(assistant_msg["result"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
