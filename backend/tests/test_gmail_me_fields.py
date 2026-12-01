"""
backend/tests/test_gmail_me_fields.py
Kiểm thử các trường gmail trong GET /auth/me:
- Trả {gmail: {connected, email, status}} đúng với từng trạng thái.
- KHÔNG BAO GIỜ trả access_token hay refresh_token trong phản hồi.
- Chế độ demo trả status not_connected.
- Hai người dùng chỉ thấy trạng thái Gmail của chính họ.
"""
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.db import init_db
from app.auth.db_auth import (
    init_auth_tables,
    upsert_user,
    create_session,
    upsert_user_google_token,
)
from app.auth.router import COOKIE_NAME
from app.main import app


FAKE_SCOPES = "https://www.googleapis.com/auth/gmail.readonly"
EXPIRY_FUTURE = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
EXPIRY_PAST = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()


def _setup_env(db_path: str, auth_mode: str = "google") -> dict:
    """Cài env và khởi DB, trả lại dict env gốc để restore."""
    orig = {}
    for k in ("DATABASE_PATH", "LLM_PROVIDER", "EMAIL_PROVIDER",
              "APP_BASE_URL", "AUTH_MODE", "TOKEN_ENCRYPTION_KEY"):
        orig[k] = os.environ.get(k)
    os.environ["DATABASE_PATH"] = db_path
    os.environ["LLM_PROVIDER"] = "fake"
    os.environ["EMAIL_PROVIDER"] = "mock"
    os.environ["APP_BASE_URL"] = "http://localhost:5173"
    os.environ["AUTH_MODE"] = auth_mode
    os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    init_db(db_path)
    init_auth_tables(db_path)
    return orig


def _restore_env(orig: dict):
    for k, v in orig.items():
        if v is not None:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


def _make_user(db_path: str, sub: str, email: str, name: str) -> dict:
    return upsert_user(
        google_sub=sub, email=email, name=name, picture=None, db_path=db_path
    )


class TestAuthMeGmailFields(unittest.TestCase):
    """Các test kiểm tra trường gmail trong /auth/me."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_me.db")
        self.orig_env = _setup_env(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()
        _restore_env(self.orig_env)

    # ------------------------------------------------------------------
    # Test 1: /auth/me không có token -> gmail.status = not_connected
    # ------------------------------------------------------------------
    def test_1_me_no_token_returns_not_connected(self):
        """GET /auth/me khi chưa có token -> gmail.status == not_connected, connected == False."""
        user = _make_user(self.db_path, "sub_no_tok", "notok@example.com", "No Token")
        session_tok = create_session(user["id"], 7, db_path=self.db_path)
        client = TestClient(app)
        client.cookies.set(COOKIE_NAME, session_tok)
        resp = client.get("/auth/me")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        gmail = data.get("gmail")
        self.assertIsNotNone(gmail, "Phải có trường 'gmail' trong phản hồi")
        self.assertFalse(gmail["connected"])
        self.assertEqual(gmail["status"], "not_connected")
        # Không được trả token
        self.assertNotIn("access_token", data)
        self.assertNotIn("refresh_token", data)
        self.assertNotIn("access_token", gmail)
        self.assertNotIn("refresh_token", gmail)

    # ------------------------------------------------------------------
    # Test 2: /auth/me với token còn hạn -> gmail.status = connected
    # ------------------------------------------------------------------
    def test_2_me_with_valid_token_returns_connected(self):
        """GET /auth/me khi có token hợp lệ còn hạn -> gmail.status == connected."""
        user = _make_user(self.db_path, "sub_valid", "valid@example.com", "Valid Token")
        upsert_user_google_token(
            user_id=user["id"],
            access_token="fake_access_token_xyz",
            refresh_token="fake_refresh_token_xyz",
            scopes=FAKE_SCOPES,
            expiry=EXPIRY_FUTURE,
            db_path=self.db_path,
        )
        session_tok = create_session(user["id"], 7, db_path=self.db_path)
        client = TestClient(app)
        client.cookies.set(COOKIE_NAME, session_tok)
        resp = client.get("/auth/me")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        gmail = data.get("gmail")
        self.assertIsNotNone(gmail)
        self.assertTrue(gmail["connected"])
        self.assertEqual(gmail["status"], "connected")
        # Không lộ token
        self.assertNotIn("access_token", data)
        self.assertNotIn("refresh_token", data)
        self.assertNotIn("access_token", gmail)
        self.assertNotIn("refresh_token", gmail)

    # ------------------------------------------------------------------
    # Test 3: /auth/me với token hết hạn và không có refresh -> expired
    # ------------------------------------------------------------------
    def test_3_me_with_expired_token_no_refresh_returns_expired(self):
        """GET /auth/me khi token hết hạn và KHÔNG có refresh_token -> gmail.status == expired."""
        user = _make_user(self.db_path, "sub_exp", "expired@example.com", "Expired Token")
        upsert_user_google_token(
            user_id=user["id"],
            access_token="expired_access_token",
            refresh_token=None,          # không có refresh token
            scopes=FAKE_SCOPES,
            expiry=EXPIRY_PAST,          # đã hết hạn
            db_path=self.db_path,
        )
        session_tok = create_session(user["id"], 7, db_path=self.db_path)
        client = TestClient(app)
        client.cookies.set(COOKIE_NAME, session_tok)
        resp = client.get("/auth/me")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        gmail = data.get("gmail")
        self.assertIsNotNone(gmail)
        self.assertFalse(gmail["connected"])
        self.assertEqual(gmail["status"], "expired")
        self.assertNotIn("access_token", data)
        self.assertNotIn("refresh_token", data)

    # ------------------------------------------------------------------
    # Test 4: Chế độ demo -> gmail.status = not_connected, demo_mode = True
    # ------------------------------------------------------------------
    def test_4_demo_mode_returns_not_connected(self):
        """AUTH_MODE=demo -> /auth/me trả gmail.status == not_connected và demo_mode == True."""
        # Đặt lại với AUTH_MODE=demo
        os.environ["AUTH_MODE"] = "demo"
        client = TestClient(app)
        # demo mode: /auth/me tự tạo phiên demo
        resp = client.get("/auth/me")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data.get("demo_mode"), "demo_mode phải là True")
        gmail = data.get("gmail")
        self.assertIsNotNone(gmail)
        self.assertFalse(gmail["connected"])
        self.assertEqual(gmail["status"], "not_connected")
        self.assertNotIn("access_token", data)
        self.assertNotIn("refresh_token", data)

    # ------------------------------------------------------------------
    # Test 5: Hai user chỉ thấy trạng thái Gmail của chính mình
    # ------------------------------------------------------------------
    def test_5_two_users_see_only_own_gmail_status(self):
        """User A kết nối Gmail, User B không. /auth/me trả đúng trạng thái cho từng user."""
        user_a = _make_user(self.db_path, "sub_a", "usera@example.com", "User A")
        user_b = _make_user(self.db_path, "sub_b", "userb@example.com", "User B")

        # Chỉ user A có token
        upsert_user_google_token(
            user_id=user_a["id"],
            access_token="access_a_xyz",
            refresh_token="refresh_a_xyz",
            scopes=FAKE_SCOPES,
            expiry=EXPIRY_FUTURE,
            db_path=self.db_path,
        )

        sess_a = create_session(user_a["id"], 7, db_path=self.db_path)
        sess_b = create_session(user_b["id"], 7, db_path=self.db_path)

        client_a = TestClient(app)
        client_a.cookies.set(COOKIE_NAME, sess_a)
        resp_a = client_a.get("/auth/me")
        self.assertEqual(resp_a.status_code, 200)
        gmail_a = resp_a.json().get("gmail")
        self.assertTrue(gmail_a["connected"], "User A phải thấy connected")
        self.assertEqual(gmail_a["status"], "connected")

        client_b = TestClient(app)
        client_b.cookies.set(COOKIE_NAME, sess_b)
        resp_b = client_b.get("/auth/me")
        self.assertEqual(resp_b.status_code, 200)
        gmail_b = resp_b.json().get("gmail")
        self.assertFalse(gmail_b["connected"], "User B phải thấy not_connected")
        self.assertEqual(gmail_b["status"], "not_connected")

    # ------------------------------------------------------------------
    # Test 6: Token hết hạn nhưng CÓ refresh_token -> vẫn connected
    # ------------------------------------------------------------------
    def test_6_expired_with_refresh_token_is_connected(self):
        """Token hết hạn nhưng CÓ refresh_token -> status == connected (có thể tự làm mới)."""
        user = _make_user(self.db_path, "sub_refresh", "refresh@example.com", "Refresh User")
        upsert_user_google_token(
            user_id=user["id"],
            access_token="expired_but_refreshable",
            refresh_token="valid_refresh_token",
            scopes=FAKE_SCOPES,
            expiry=EXPIRY_PAST,  # hết hạn
            db_path=self.db_path,
        )
        session_tok = create_session(user["id"], 7, db_path=self.db_path)
        client = TestClient(app)
        client.cookies.set(COOKIE_NAME, session_tok)
        resp = client.get("/auth/me")
        self.assertEqual(resp.status_code, 200)
        gmail = resp.json().get("gmail")
        self.assertTrue(gmail["connected"],
                        "Có refresh_token -> vẫn connected, không phải expired")
        self.assertEqual(gmail["status"], "connected")


if __name__ == "__main__":
    unittest.main()
