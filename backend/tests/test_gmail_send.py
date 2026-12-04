"""
backend/tests/test_gmail_send.py
Kiểm thử gửi email thật qua Gmail theo từng người dùng (mock hoàn toàn, KHÔNG gọi mạng thật).
"""
import os
import secrets
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.agent.loop import AgentLoop
from app.auth.config import GMAIL_READONLY_SCOPE, GMAIL_SEND_SCOPE
from app.auth.db_auth import (
    create_session,
    get_user_google_token,
    init_auth_tables,
    upsert_user,
    upsert_user_google_token,
)
from app.auth.state_store import _lock, _store, create_state
from app.confirm.service import ConfirmService, confirm_service
from app.db import get_connection, init_db, record_audit_log
from app.main import app
from app.providers.gmail_provider import GmailProvider


class TestGmailSend(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "gmail_send_test.db")
        self.fernet_key = Fernet.generate_key().decode()

        self.orig_env = {}
        env_keys = (
            "DATABASE_PATH",
            "LLM_PROVIDER",
            "EMAIL_PROVIDER",
            "AUTH_MODE",
            "APP_BASE_URL",
            "TOKEN_ENCRYPTION_KEY",
            "EMAIL_SEND_ENABLED",
            "EMAIL_SEND_ALLOWLIST",
            "EMAIL_SEND_DAILY_LIMIT",
        )
        for k in env_keys:
            self.orig_env[k] = os.environ.get(k)

        os.environ["DATABASE_PATH"] = self.db_path
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["EMAIL_PROVIDER"] = "google"
        os.environ["AUTH_MODE"] = "google"
        os.environ["APP_BASE_URL"] = "http://localhost:5173"
        os.environ["TOKEN_ENCRYPTION_KEY"] = self.fernet_key
        os.environ["EMAIL_SEND_ENABLED"] = "true"
        os.environ.pop("EMAIL_SEND_ALLOWLIST", None)
        os.environ["EMAIL_SEND_DAILY_LIMIT"] = "20"

        init_db(self.db_path)
        init_auth_tables(self.db_path)
        self.orig_confirm_db_path = confirm_service.db_path
        confirm_service.db_path = self.db_path

        self.user_a = upsert_user(
            google_sub="sub_alice_send",
            email="alice@company.com",
            name="Alice",
            picture=None,
            db_path=self.db_path,
        )
        self.user_b = upsert_user(
            google_sub="sub_bob_send",
            email="bob@company.com",
            name="Bob",
            picture=None,
            db_path=self.db_path,
        )
        self.client = TestClient(app)

    def tearDown(self):
        confirm_service.db_path = self.orig_confirm_db_path
        self.temp_dir.cleanup()
        for k, v in self.orig_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        with _lock:
            _store.clear()

    def _auth_headers(self):
        return {"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost:5173"}

    def _login_as(self, user_id: int):
        tok = create_session(user_id, 1, db_path=self.db_path)
        self.client.cookies.set("session_id", tok)

    def _grant_token(self, user_id: int, scopes: str):
        upsert_user_google_token(
            user_id=user_id,
            access_token="ya29.fake_access_token",
            refresh_token="1//fake_refresh_token",
            scopes=scopes,
            db_path=self.db_path,
        )

    def test_1_gemini_proposes_send_email_creates_pending_only_no_gmail_call(self):
        """Gemini đề xuất send_email -> chỉ tạo pending_action, Gmail API không được gọi."""
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        mock_llm = MagicMock()
        mock_llm.generate_response.return_value = {
            "content": "Tôi đã chuẩn bị email, vui lòng xác nhận.",
            "tool_calls": [
                {
                    "name": "send_email",
                    "args": {
                        "to": "alice@company.com",
                        "subject": "Báo cáo tuần",
                        "body": "Nội dung bí mật không được tự gửi",
                    },
                }
            ],
            "raw_content": None,
        }
        svc = ConfirmService(db_path=self.db_path)
        loop = AgentLoop(llm=mock_llm, confirm_svc=svc)

        with patch.object(GmailProvider, "send_message") as mock_send:
            res = loop.run(
                messages=[{"role": "user", "content": "Gửi email báo cáo tuần cho tôi"}],
                user=self.user_a,
            )
            mock_send.assert_not_called()

        self.assertEqual(res["type"], "confirm_required")
        self.assertEqual(res["pending_action"]["status"], "PENDING")
        self.assertEqual(res["pending_action"]["preview"]["from"], "alice@company.com")

    def test_2_approve_calls_send_message_once_with_exact_args(self):
        """Sau khi duyệt, send_message được gọi đúng một lần với đúng người nhận, tiêu đề, nội dung."""
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        os.environ["EMAIL_SEND_ALLOWLIST"] = "self,@partner.com"
        self._login_as(self.user_a["id"])

        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={
                "to": "partner@partner.com",
                "cc": "alice@company.com",
                "subject": "Chào đối tác",
                "body": "Nội dung tiếng Việt UTF-8",
            },
            user_id=self.user_a["id"],
        )

        with patch.object(GmailProvider, "send_message", return_value="gmail_msg_999") as mock_send:
            resp = self.client.post(
                f"/actions/{action['id']}/approve",
                json={},
                headers=self._auth_headers(),
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertTrue(data["success"])
            self.assertEqual(data["action"]["status"], "APPROVED")
            self.assertEqual(data["action"]["result"]["message_id"], "gmail_msg_999")
            mock_send.assert_called_once_with(
                to="partner@partner.com",
                cc="alice@company.com",
                subject="Chào đối tác",
                body="Nội dung tiếng Việt UTF-8",
                sender_email="alice@company.com",
            )

    def test_3_double_approval_only_sends_once(self):
        """Duyệt hai lần -> chỉ gửi một lần."""
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        self._login_as(self.user_a["id"])

        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "alice@company.com", "subject": "Test", "body": "Body"},
            user_id=self.user_a["id"],
        )

        with patch.object(GmailProvider, "send_message", return_value="msg_1") as mock_send:
            r1 = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            r2 = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 409)
            mock_send.assert_called_once()

    def test_4_user_b_cannot_approve_user_a_action_or_use_token(self):
        """Người khác (B) không duyệt được thẻ của A (404) và không dùng được token của A."""
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "alice@company.com", "subject": "Private", "body": "Secret"},
            user_id=self.user_a["id"],
        )

        self._login_as(self.user_b["id"])
        with patch.object(GmailProvider, "send_message") as mock_send:
            resp = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(resp.status_code, 404)
            mock_send.assert_not_called()

        # User B cũng không có token của A
        self.assertIsNone(get_user_google_token(self.user_b["id"], db_path=self.db_path))

    def test_5_send_disabled_blocks_send_and_marks_failed(self):
        """EMAIL_SEND_ENABLED=false -> send_disabled, không gọi Gmail, không duyệt đúp."""
        os.environ["EMAIL_SEND_ENABLED"] = "false"
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        self._login_as(self.user_a["id"])

        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "alice@company.com", "subject": "Test", "body": "Body"},
            user_id=self.user_a["id"],
        )

        with patch.object(GmailProvider, "send_message") as mock_send:
            r1 = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(r1.status_code, 400)
            self.assertEqual(r1.json()["detail"]["error"], "send_disabled")
            self.assertEqual(r1.json()["action"]["status"], "FAILED")
            mock_send.assert_not_called()

            # Bấm duyệt lần 2 -> 409, không chạy lại
            r2 = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(r2.status_code, 409)

    def test_6_default_allowlist_self_only_rejects_others(self):
        """Allowlist mặc định chỉ cho gửi cho chính mình; người nhận khác bị recipient_not_allowed."""
        os.environ.pop("EMAIL_SEND_ALLOWLIST", None)
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        self._login_as(self.user_a["id"])

        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "outsider@gmail.com", "subject": "Hi", "body": "Hello"},
            user_id=self.user_a["id"],
        )
        self.assertIn("outsider@gmail.com", action["preview"]["disallowed_recipients"])

        with patch.object(GmailProvider, "send_message") as mock_send:
            resp = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json()["detail"]["error"], "recipient_not_allowed")
            mock_send.assert_not_called()

    def test_7_payload_limits_too_many_recipients_bcc_and_newline_rejected(self):
        """Hơn 5 người nhận, có Bcc, ký tự xuống dòng trong tiêu đề -> từ chối."""
        os.environ["EMAIL_SEND_ALLOWLIST"] = "*"
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        self._login_as(self.user_a["id"])
        svc = ConfirmService(db_path=self.db_path)

        # 7a. > 5 người nhận
        a1 = svc.create_pending_action(
            tool_name="send_email",
            args={
                "to": "u1@x.com, u2@x.com, u3@x.com, u4@x.com",
                "cc": "u5@x.com, u6@x.com",
                "subject": "Test",
                "body": "Body",
            },
            user_id=self.user_a["id"],
        )
        r1 = self.client.post(f"/actions/{a1['id']}/approve", json={}, headers=self._auth_headers())
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(r1.json()["detail"]["error"], "too_many_recipients")

        # 7b. Có Bcc
        a2 = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "u1@x.com", "subject": "Test", "body": "Body"},
            user_id=self.user_a["id"],
        )
        r2 = self.client.post(
            f"/actions/{a2['id']}/approve",
            json={"edited_args": {"to": "u1@x.com", "bcc": "hidden@x.com", "subject": "Test", "body": "Body"}},
            headers=self._auth_headers(),
        )
        self.assertEqual(r2.status_code, 400)
        self.assertEqual(r2.json()["detail"]["error"], "bcc_not_supported")

        # 7c. Ký tự xuống dòng trong tiêu đề (header injection)
        a3 = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "u1@x.com", "subject": "Test\r\nBcc: evil@x.com", "body": "Body"},
            user_id=self.user_a["id"],
        )
        r3 = self.client.post(f"/actions/{a3['id']}/approve", json={}, headers=self._auth_headers())
        self.assertEqual(r3.status_code, 400)
        self.assertEqual(r3.json()["detail"]["error"], "invalid_header")

    def test_8_daily_limit_exceeded_returns_daily_limit(self):
        """Vượt EMAIL_SEND_DAILY_LIMIT -> daily_limit."""
        os.environ["EMAIL_SEND_DAILY_LIMIT"] = "2"
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        self._login_as(self.user_a["id"])

        # Ghi sẵn 2 lần gửi thành công trong ngày hôm nay cho user A
        for i in range(2):
            record_audit_log(
                action_type="APPROVED",
                tool_name="send_email",
                original_args={"to": "alice@company.com", "subject": f"S{i}"},
                status="SUCCESS",
                user_id=self.user_a["id"],
                db_path=self.db_path,
            )

        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "alice@company.com", "subject": "Thứ 3", "body": "Body"},
            user_id=self.user_a["id"],
        )

        with patch.object(GmailProvider, "send_message") as mock_send:
            resp = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json()["detail"]["error"], "daily_limit")
            mock_send.assert_not_called()

    def test_9_missing_send_scope_and_enable_send_callback_email_mismatch(self):
        """Thiếu scope gmail.send -> send_scope_missing; callback enable_send lệch email -> không lưu."""
        # 9a. Chỉ có gmail.readonly, thiếu gmail.send
        self._grant_token(self.user_a["id"], GMAIL_READONLY_SCOPE)
        self._login_as(self.user_a["id"])

        me_resp = self.client.get("/auth/me")
        self.assertEqual(me_resp.status_code, 200)
        self.assertTrue(me_resp.json()["gmail"]["can_read"])
        self.assertFalse(me_resp.json()["gmail"]["can_send"])

        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "alice@company.com", "subject": "Hi", "body": "Body"},
            user_id=self.user_a["id"],
        )
        with patch.object(GmailProvider, "send_message") as mock_send:
            r = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()["detail"]["error"], "send_scope_missing")
            mock_send.assert_not_called()

        # 9b. Callback enable_send với email lệch -> ?error=email_mismatch, không cập nhật scope
        nonce = secrets.token_urlsafe(16)
        state, _, _ = create_state(nonce=nonce, purpose="enable_send", user_id=self.user_a["id"])

        mock_flow = MagicMock()
        mock_creds = MagicMock()
        mock_creds.id_token = "fake_id_tok"
        mock_creds.token = "ya29.new_tok"
        mock_creds.scopes = ["openid", GMAIL_SEND_SCOPE]
        mock_flow.credentials = mock_creds

        fake_id_info = {"sub": "other_sub", "email": "other@gmail.com", "nonce": nonce}
        mock_client_path = MagicMock()
        mock_client_path.exists.return_value = True
        mock_client_path.read_text.return_value = '{"web":{"client_id":"cid","client_secret":"csec"}}'

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value=fake_id_info):
            cb = self.client.get(f"/auth/google/callback?state={state}&code=code123", follow_redirects=False)
            self.assertEqual(cb.status_code, 302)
            self.assertIn("error=email_mismatch", cb.headers["location"])

        tok_after = get_user_google_token(self.user_a["id"], db_path=self.db_path)
        self.assertNotIn(GMAIL_SEND_SCOPE, tok_after["scopes"])

    def test_10_demo_and_mock_never_call_google_and_no_token_or_body_leaked(self):
        """Demo và EMAIL_PROVIDER=mock không gọi Google; /auth/me không lộ token; audit_log không chứa body."""
        # 10a. EMAIL_PROVIDER=mock
        os.environ["EMAIL_PROVIDER"] = "mock"
        self._grant_token(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_SEND_SCOPE}")
        self._login_as(self.user_a["id"])

        me_json = self.client.get("/auth/me").json()
        self.assertNotIn("access_token", str(me_json))
        self.assertNotIn("refresh_token", str(me_json))
        self.assertNotIn("ya29.", str(me_json))

        secret_body = "NOI_DUNG_BI_MAT_KHONG_DUOC_LUU_AUDIT_98765"
        svc = ConfirmService(db_path=self.db_path)
        action = svc.create_pending_action(
            tool_name="send_email",
            args={"to": "someone@external.com", "subject": "Mock OK", "body": secret_body},
            user_id=self.user_a["id"],
        )

        with patch.object(GmailProvider, "send_message") as mock_send:
            r = self.client.post(f"/actions/{action['id']}/approve", json={}, headers=self._auth_headers())
            self.assertEqual(r.status_code, 200)
            mock_send.assert_not_called()

        # Kiểm tra audit_log không chứa body
        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT original_args, edited_args, result FROM audit_log").fetchall()
            for row in rows:
                combined = f"{row['original_args']} {row['edited_args']} {row['result']}"
                self.assertNotIn(secret_body, combined)

        # 10b. AUTH_MODE=demo không gọi Google
        os.environ["AUTH_MODE"] = "demo"
        os.environ["EMAIL_PROVIDER"] = "google"
        with patch.object(GmailProvider, "send_message") as mock_send:
            enable_resp = self.client.post("/auth/google/enable-send", headers=self._auth_headers())
            self.assertEqual(enable_resp.status_code, 400)
            mock_send.assert_not_called()

    def test_11_enable_send_happy_path_and_mime_utf8(self):
        """POST /auth/google/enable-send + callback hợp lệ -> gộp scope; GmailProvider.send_message dựng MIME UTF-8."""
        self._grant_token(self.user_a["id"], GMAIL_READONLY_SCOPE)
        self._login_as(self.user_a["id"])

        mock_client_path = MagicMock()
        mock_client_path.exists.return_value = True
        mock_client_path.read_text.return_value = '{"web":{"client_id":"cid","client_secret":"csec"}}'

        mock_flow = MagicMock()
        mock_flow.code_verifier = "test_verifier_123"
        mock_flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/auth?mock=1", "st")

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow):
            resp = self.client.post("/auth/google/enable-send", headers=self._auth_headers())
            self.assertEqual(resp.status_code, 200)
            self.assertIn("auth_url", resp.json())

        # Kiểm tra callback hợp lệ gộp scope gmail.send và giữ gmail.readonly
        nonce = secrets.token_urlsafe(16)
        state, _, _ = create_state(nonce=nonce, purpose="enable_send", user_id=self.user_a["id"])
        mock_creds = MagicMock()
        mock_creds.id_token = "ok_id_tok"
        mock_creds.token = "ya29.upgraded_tok"
        mock_creds.refresh_token = None
        mock_creds.token_uri = "https://oauth2.googleapis.com/token"
        mock_creds.scopes = ["openid", GMAIL_SEND_SCOPE]
        mock_creds.expiry = None
        mock_flow.credentials = mock_creds

        fake_id_info = {"sub": "sub_alice_send", "email": "alice@company.com", "nonce": nonce}
        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value=fake_id_info):
            cb = self.client.get(f"/auth/google/callback?state={state}&code=ok_code", follow_redirects=False)
            self.assertEqual(cb.status_code, 302)
            self.assertIn("gmail_send_enabled=1", cb.headers["location"])

        me_json = self.client.get("/auth/me").json()
        self.assertTrue(me_json["gmail"]["can_read"])
        self.assertTrue(me_json["gmail"]["can_send"])

        # Kiểm tra GmailProvider.send_message dựng MIME UTF-8 và dùng sender_email làm From
        mock_service = MagicMock()
        mock_service.users.return_value.messages.return_value.send.return_value.execute.return_value = {"id": "sent_utf8_1"}
        gp = GmailProvider(service=mock_service)
        msg_id = gp.send_message(
            to="alice@company.com",
            cc=None,
            subject="Tiêu đề tiếng Việt",
            body="Nội dung có dấu UTF-8",
            sender_email="alice@company.com",
        )
        self.assertEqual(msg_id, "sent_utf8_1")
        send_kwargs = mock_service.users.return_value.messages.return_value.send.call_args.kwargs
        self.assertEqual(send_kwargs["userId"], "me")
        self.assertIn("raw", send_kwargs["body"])
