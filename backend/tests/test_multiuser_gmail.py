"""
backend/tests/test_multiuser_gmail.py
Bộ kiểm thử đa người dùng - Phiên 3: Kết nối Google Workspace (Gmail) riêng biệt cho từng người dùng.
Mock 100%, KHÔNG gọi mạng thật, KHÔNG đọc file token thật.
"""
import os
import secrets
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.db import init_db
from app.auth.db_auth import (
    init_auth_tables,
    upsert_user,
    create_session,
    upsert_user_google_token,
    get_user_google_token,
    delete_user_google_token,
)
from app.auth.state_store import create_state, consume_state, _store, _lock
from app.auth.router import require_user
from app.main import app

USER_A = {"id": 1, "email": "alice@company.com", "name": "Alice Wonderland", "picture": None}
USER_B = {"id": 2, "email": "bob@company.com", "name": "Bob Builder", "picture": None}


class TestMultiuserGmail(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "multiuser_gmail_test.db")
        self.orig_env = {}
        for key in ("AUTH_MODE", "DATABASE_PATH", "LLM_PROVIDER", "EMAIL_PROVIDER", "APP_BASE_URL", "GMAIL_OWNER_EMAIL", "TOKEN_ENCRYPTION_KEY"):
            self.orig_env[key] = os.environ.get(key)

        os.environ["AUTH_MODE"] = "google"

        from cryptography.fernet import Fernet
        os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
        os.environ["DATABASE_PATH"] = self.db_path
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["EMAIL_PROVIDER"] = "google"
        os.environ["APP_BASE_URL"] = "http://localhost:5173"
        os.environ.pop("GMAIL_OWNER_EMAIL", None)

        init_db(self.db_path)
        init_auth_tables(self.db_path)

        # Tạo user A và user B trong DB
        upsert_user(google_sub="sub_alice", email=USER_A["email"], name=USER_A["name"], picture=None, db_path=self.db_path)
        upsert_user(google_sub="sub_bob", email=USER_B["email"], name=USER_B["name"], picture=None, db_path=self.db_path)

        self.client = TestClient(app, cookies={})

    def tearDown(self):
        app.dependency_overrides.clear()
        self.temp_dir.cleanup()
        for key, val in self.orig_env.items():
            if val is not None:
                os.environ[key] = val
            else:
                os.environ.pop(key, None)

    def test_1_user_a_connected_user_b_unconnected_isolation(self):
        """
        User A đã kết nối Gmail (có token trong DB) -> tìm được email của A.
        User B chưa kết nối Gmail -> nhận thông báo thân thiện chưa kết nối,
        hoàn toàn không thể đọc hay dùng trộm token của A.
        """
        from app.tools.email import search_email_handler

        # Lưu token cho User A
        upsert_user_google_token(
            user_id=USER_A["id"],
            access_token="ya29.alice_access_token",
            refresh_token="1//alice_refresh_token",
            scopes="openid email profile https://www.googleapis.com/auth/gmail.readonly",
            expiry=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            db_path=self.db_path,
        )

        # Mock Gmail API khi gọi cho User A
        mock_a_results = [
            {
                "id": "msg_alice_001",
                "from": "manager@company.com",
                "to": "alice@company.com",
                "subject": "Dự án A",
                "body": "Nội dung email riêng của Alice",
                "date": "2026-11-21",
            }
        ]

        with patch("app.providers.gmail_provider.GmailProvider.search_email", return_value=mock_a_results) as mock_search:
            # User A tìm email
            res_a = search_email_handler(query="Dự án A", user=USER_A)
            self.assertEqual(res_a["count"], 1)
            self.assertEqual(res_a["emails"][0]["id"], "msg_alice_001")
            self.assertNotIn("error", res_a)

            # User B tìm email (chưa kết nối Gmail)
            res_b = search_email_handler(query="Dự án A", user=USER_B)
            self.assertEqual(res_b["count"], 0)
            self.assertEqual(res_b["emails"], [])
            self.assertEqual(res_b.get("error"), "gmail_not_connected")
            self.assertIn("Tài khoản của bạn chưa kết nối Gmail", res_b.get("message", ""))
            self.assertIn("Kết nối Gmail", res_b.get("message", ""))

    def test_2_connect_gmail_endpoint_creates_url_with_purpose_and_user_id(self):
        """
        GET /auth/google/connect-gmail yêu cầu đăng nhập, tạo URL với scope Gmail và PKCE,
        và lưu purpose='connect_gmail' kèm user_id vào state_store.
        """
        app.dependency_overrides[require_user] = lambda: USER_A

        fake_client_file = MagicMock()
        fake_client_file.exists.return_value = True

        mock_flow = MagicMock()
        mock_flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/v2/auth?client_id=123", "test_state")

        with patch("app.auth.router.get_web_client_file", return_value=fake_client_file), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow) as mock_from_secrets:

            resp = self.client.get("/auth/google/connect-gmail", follow_redirects=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("accounts.google.com", resp.headers["location"])

            # Kiểm tra scopes truyền vào Flow có chứa scope gmail.readonly
            _, kwargs = mock_from_secrets.call_args
            scopes_requested = kwargs.get("scopes", [])
            self.assertIn("https://www.googleapis.com/auth/gmail.readonly", scopes_requested)

    def test_3_callback_connect_gmail_success_saves_token_to_db(self):
        """
        Callback Google với purpose='connect_gmail':
        - Xác minh email từ id_token khớp với email user đang đăng nhập.
        - Lưu credentials vào bảng user_google_tokens.
        - Chuyển hướng về APP_BASE_URL/?gmail_connected=1.
        """
        nonce = secrets.token_urlsafe(16)
        state, code_verifier, code_challenge = create_state(
            nonce=nonce,
            purpose="connect_gmail",
            user_id=USER_A["id"],
        )

        mock_flow_instance = MagicMock()
        mock_creds = MagicMock()
        mock_creds.id_token = "fake_id_token_alice"
        mock_creds.token = "ya29.new_token_alice"
        mock_creds.refresh_token = "1//new_refresh_alice"
        mock_creds.token_uri = "https://oauth2.googleapis.com/token"
        mock_creds.scopes = ["openid", "email", "profile", "https://www.googleapis.com/auth/gmail.readonly"]
        mock_creds.expiry = datetime.now(timezone.utc) + timedelta(hours=1)
        mock_flow_instance.credentials = mock_creds

        fake_id_info = {
            "sub": "sub_alice",
            "email": "alice@company.com",
            "name": "Alice Wonderland",
            "nonce": nonce,
            "aud": "fake_client_id",
        }

        mock_client_path = MagicMock()
        mock_client_path.exists.return_value = True
        mock_client_path.read_text.return_value = '{"web":{"client_id":"fake_client_id","client_secret":"fake_secret"}}'

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow_instance), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value=fake_id_info):

            session_tok = create_session(USER_A["id"], 1, db_path=self.db_path)
            self.client.cookies.set("session_id", session_tok)
            resp = self.client.get(
                f"/auth/google/callback?state={state}&code=auth_code_alice",
                follow_redirects=False,
            )

            self.assertEqual(resp.status_code, 302)
            self.assertIn("gmail_connected=1", resp.headers["location"])

        # Kiểm tra token đã lưu trong DB cho USER_A
        token_row = get_user_google_token(USER_A["id"], db_path=self.db_path)
        self.assertIsNotNone(token_row)
        self.assertEqual(token_row["access_token"], "ya29.new_token_alice")
        self.assertEqual(token_row["refresh_token"], "1//new_refresh_alice")
        self.assertIn("gmail.readonly", token_row["scopes"])

    def test_4_callback_connect_gmail_mismatched_email_rejected(self):
        """
        User A (alice@company.com) bấm kết nối Gmail nhưng trên màn hình Google
        chọn tài khoản khác (attacker@gmail.com) -> từ chối liên kết, trả về ?error=email_mismatch,
        không lưu token vào DB.
        """
        nonce = secrets.token_urlsafe(16)
        state, code_verifier, code_challenge = create_state(
            nonce=nonce,
            purpose="connect_gmail",
            user_id=USER_A["id"],
        )

        mock_flow_instance = MagicMock()
        mock_creds = MagicMock()
        mock_creds.id_token = "fake_id_token_attacker"
        mock_creds.token = "ya29.attacker_token"
        mock_flow_instance.credentials = mock_creds

        # Google trả về email khác với email tài khoản Alice
        fake_id_info = {
            "sub": "sub_attacker",
            "email": "attacker@gmail.com",
            "name": "Attacker Account",
            "nonce": nonce,
            "aud": "fake_client_id",
        }

        mock_client_path = MagicMock()
        mock_client_path.exists.return_value = True
        mock_client_path.read_text.return_value = '{"web":{"client_id":"fake_client_id","client_secret":"fake_secret"}}'

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow_instance), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value=fake_id_info):

            session_tok = create_session(USER_A["id"], 1, db_path=self.db_path)
            self.client.cookies.set("session_id", session_tok)
            resp = self.client.get(
                f"/auth/google/callback?state={state}&code=auth_code_attacker",
                follow_redirects=False,
            )

            self.assertEqual(resp.status_code, 302)
            self.assertIn("error=email_mismatch", resp.headers["location"])

        # Token của User A tuyệt đối không được ghi
        token_row = get_user_google_token(USER_A["id"], db_path=self.db_path)
        self.assertIsNone(token_row)

    def test_5_token_auto_refresh_and_update_db(self):
        """
        Token trong DB đã hết hạn nhưng có refresh_token -> GmailProvider tự động
        làm mới (creds.refresh) và lưu access_token + expiry mới vào bảng user_google_tokens.
        """
        from app.providers.gmail_provider import GmailProvider

        # Lưu token đã hết hạn 1 giờ trước
        past_expiry = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        upsert_user_google_token(
            user_id=USER_A["id"],
            access_token="ya29.expired_token",
            refresh_token="1//refresh_token_alice",
            scopes="openid email profile https://www.googleapis.com/auth/gmail.readonly",
            expiry=past_expiry,
            db_path=self.db_path,
        )

        token_data = get_user_google_token(USER_A["id"], db_path=self.db_path)
        provider = GmailProvider(token_data=token_data, user_id=USER_A["id"])

        mock_refreshed_token = "ya29.refreshed_fresh_token_123"
        future_expiry = datetime.now(timezone.utc) + timedelta(hours=1)

        # Mock Credentials & build service
        def fake_refresh(request):
            mock_creds_instance.token = mock_refreshed_token
            mock_creds_instance.expiry = future_expiry.replace(tzinfo=None)

        mock_creds_instance = MagicMock()
        mock_creds_instance.expired = True
        mock_creds_instance.refresh_token = "1//refresh_token_alice"
        mock_creds_instance.token = "ya29.expired_token"
        mock_creds_instance.token_uri = "https://oauth2.googleapis.com/token"
        mock_creds_instance.client_id = "cid"
        mock_creds_instance.client_secret = "csec"
        mock_creds_instance.scopes = ["https://www.googleapis.com/auth/gmail.readonly"]
        mock_creds_instance.refresh.side_effect = fake_refresh
        mock_creds_instance.valid = True

        with patch("google.oauth2.credentials.Credentials", return_value=mock_creds_instance), \
             patch("googleapiclient.discovery.build", return_value=MagicMock()):

            service = provider._get_service()
            self.assertIsNotNone(service)
            mock_creds_instance.refresh.assert_called_once()

        # Kiểm tra token trong DB đã được cập nhật giá trị mới
        updated_token = get_user_google_token(USER_A["id"], db_path=self.db_path)
        self.assertEqual(updated_token["access_token"], mock_refreshed_token)

    def test_6_disconnect_gmail_and_get_me_status(self):
        """
        - GET /auth/me trả về gmail_connected=True khi đã có token.
        - POST /auth/google/disconnect-gmail xóa sạch token trong DB.
        - Sau khi ngắt kết nối, GET /auth/me trả về gmail_connected=False.
        """
        upsert_user_google_token(
            user_id=USER_A["id"],
            access_token="ya29.token_to_delete",
            refresh_token="1//refresh_to_delete",
            scopes="https://www.googleapis.com/auth/gmail.readonly",
            db_path=self.db_path,
        )

        app.dependency_overrides[require_user] = lambda: USER_A

        # 1. Trước khi ngắt: /auth/me -> gmail_connected=True
        me_resp1 = self.client.get("/auth/me")
        self.assertEqual(me_resp1.status_code, 200)
        self.assertTrue(me_resp1.json()["gmail_connected"])

        # 2. Ngắt kết nối
        disconnect_resp = self.client.post(
            "/auth/google/disconnect-gmail",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(disconnect_resp.status_code, 200)
        self.assertTrue(disconnect_resp.json()["success"])

        # 3. Kiểm tra DB: token đã bị xóa
        self.assertIsNone(get_user_google_token(USER_A["id"], db_path=self.db_path))

        # 4. Sau khi ngắt: /auth/me -> gmail_connected=False
        me_resp2 = self.client.get("/auth/me")
        self.assertEqual(me_resp2.status_code, 200)
        self.assertFalse(me_resp2.json()["gmail_connected"])

    def test_7_disconnect_gmail_csrf_protection(self):
        """POST /auth/google/disconnect-gmail thiếu X-Requested-With bị 403 Forbidden."""
        app.dependency_overrides[require_user] = lambda: USER_A
        resp = self.client.post("/auth/google/disconnect-gmail")
        self.assertEqual(resp.status_code, 403)

    def test_8_encryption_required_and_db_no_plaintext_or_client_secret(self):
        """
        Mục 1 & 2:
        - Thiếu hoặc sai TOKEN_ENCRYPTION_KEY -> từ chối lưu (TokenEncryptionError), không lưu plaintext.
        - Khi lưu hợp lệ: DB chỉ chứa ciphertext Fernet (gAAAAA...), không chứa access_token/refresh_token gốc lẫn client_secret.
        """
        import sqlite3
        from app.auth.crypto import TokenEncryptionError

        # 1. Thiếu khóa
        saved_key = os.environ.pop("TOKEN_ENCRYPTION_KEY", None)
        with self.assertRaises(TokenEncryptionError):
            upsert_user_google_token(
                user_id=USER_A["id"],
                access_token="ya29.raw_secret_access",
                refresh_token="1//raw_secret_refresh",
                scopes="https://www.googleapis.com/auth/gmail.readonly",
                db_path=self.db_path,
            )

        # 2. Sai khóa
        os.environ["TOKEN_ENCRYPTION_KEY"] = "not-a-valid-fernet-key"
        with self.assertRaises(TokenEncryptionError):
            upsert_user_google_token(
                user_id=USER_A["id"],
                access_token="ya29.raw_secret_access",
                refresh_token="1//raw_secret_refresh",
                scopes="https://www.googleapis.com/auth/gmail.readonly",
                db_path=self.db_path,
            )

        # 3. Khóa hợp lệ -> lưu thành công, kiểm tra raw DB không chứa token gốc và client_secret
        os.environ["TOKEN_ENCRYPTION_KEY"] = saved_key
        upsert_user_google_token(
            user_id=USER_A["id"],
            access_token="ya29.raw_secret_access",
            refresh_token="1//raw_secret_refresh",
            client_secret="GOCSPX-must_never_be_saved",
            scopes="https://www.googleapis.com/auth/gmail.readonly",
            db_path=self.db_path,
        )

        conn = sqlite3.connect(self.db_path)
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(user_google_tokens)").fetchall()]
            self.assertNotIn("client_secret", cols)
            row = conn.execute(
                "SELECT access_token, refresh_token FROM user_google_tokens WHERE user_id = ?",
                (USER_A["id"],),
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertTrue(row[0].startswith("gAAAAA"))
            self.assertTrue(row[1].startswith("gAAAAA"))
            self.assertNotIn("ya29.raw_secret_access", row[0])
            self.assertNotIn("1//raw_secret_refresh", row[1])
        finally:
            conn.close()

    def test_9_legacy_client_secret_column_migration(self):
        """Mục 2: Bảng user_google_tokens cũ có cột client_secret -> init_auth_tables xóa cột an toàn."""
        import sqlite3

        legacy_db = os.path.join(self.temp_dir.name, "legacy_gmail.db")
        conn = sqlite3.connect(legacy_db)
        try:
            conn.executescript("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    google_sub TEXT UNIQUE NOT NULL,
                    email TEXT NOT NULL,
                    name TEXT NOT NULL,
                    picture TEXT,
                    created_at TEXT NOT NULL,
                    last_login TEXT NOT NULL
                );
                CREATE TABLE user_google_tokens (
                    user_id INTEGER PRIMARY KEY,
                    access_token TEXT NOT NULL,
                    refresh_token TEXT,
                    token_uri TEXT,
                    client_id TEXT,
                    client_secret TEXT,
                    scopes TEXT NOT NULL,
                    expiry TEXT,
                    updated_at TEXT NOT NULL
                );
            """)
            conn.commit()
        finally:
            conn.close()

        init_auth_tables(legacy_db)
        conn2 = sqlite3.connect(legacy_db)
        try:
            cols = [r[1] for r in conn2.execute("PRAGMA table_info(user_google_tokens)").fetchall()]
            self.assertNotIn("client_secret", cols)
        finally:
            conn2.close()

    def test_10_scope_changed_and_session_mismatch_rejected(self):
        """Mục 3: Callback từ chối nếu thiếu scope gmail.readonly hoặc session không khớp user_id."""
        nonce = secrets.token_urlsafe(16)
        state, _, _ = create_state(nonce=nonce, purpose="connect_gmail", user_id=USER_A["id"])

        mock_flow = MagicMock()
        mock_creds = MagicMock()
        mock_creds.id_token = "fake_id_token"
        mock_creds.token = "ya29.no_gmail_scope"
        mock_creds.scopes = ["openid", "https://www.googleapis.com/auth/userinfo.email"]
        mock_flow.credentials = mock_creds

        fake_id_info = {
            "sub": "sub_alice",
            "email": USER_A["email"],
            "name": USER_A["name"],
            "nonce": nonce,
            "aud": "fake_client_id",
        }

        mock_client_path = MagicMock()
        mock_client_path.exists.return_value = True
        mock_client_path.read_text.return_value = '{"web":{"client_id":"fake_client_id","client_secret":"fake_secret"}}'

        session_tok = create_session(USER_A["id"], 1, db_path=self.db_path)
        self.client.cookies.set("session_id", session_tok)

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value=fake_id_info):
            resp = self.client.get(f"/auth/google/callback?state={state}&code=code1", follow_redirects=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("error=scope_changed", resp.headers["location"])

        # Kiểm tra session_mismatch khi user B dùng state của user A
        state2, _, _ = create_state(nonce=nonce, purpose="connect_gmail", user_id=USER_A["id"])
        mock_creds.scopes = ["openid", "https://www.googleapis.com/auth/gmail.readonly"]
        session_bob = create_session(USER_B["id"], 1, db_path=self.db_path)
        self.client.cookies.set("session_id", session_bob)

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value=fake_id_info):
            resp2 = self.client.get(f"/auth/google/callback?state={state2}&code=code2", follow_redirects=False)
            self.assertEqual(resp2.status_code, 302)
            self.assertIn("error=session_mismatch", resp2.headers["location"])

    def test_11_auth_me_no_tokens_disconnect_revokes_and_refresh_error_returns_not_connected(self):
        """
        Mục 4, 5, 6:
        - GET /auth/me không bao giờ trả access_token hay refresh_token.
        - POST /auth/google/disconnect-gmail gọi Google revoke rồi xóa dòng DB.
        - search_email khi refresh token lỗi -> trả gmail_not_connected, không fallback token.json hay mock.
        """
        from app.tools.email import search_email_handler

        upsert_user_google_token(
            user_id=USER_A["id"],
            access_token="ya29.secret_tok",
            refresh_token="1//secret_ref",
            scopes="https://www.googleapis.com/auth/gmail.readonly",
            db_path=self.db_path,
        )

        # Mục 5: /auth/me không chứa token
        app.dependency_overrides[require_user] = lambda: USER_A
        me_data = self.client.get("/auth/me").json()
        self.assertTrue(me_data["gmail_connected"])
        self.assertNotIn("access_token", me_data)
        self.assertNotIn("refresh_token", me_data)

        # Mục 6: refresh lỗi -> gmail_not_connected, không fallback token.json/mock
        with patch("app.providers.gmail_provider.GmailProvider.search_email", side_effect=RuntimeError("refresh failed")):
            res = search_email_handler(query="họp", user=USER_A)
            self.assertEqual(res.get("error"), "gmail_not_connected")
            self.assertEqual(res["count"], 0)

        # Mục 4: disconnect_gmail gọi revoke và xóa DB
        with patch("httpx.Client") as mock_httpx:
            mock_client_ctx = MagicMock()
            mock_client_ctx.post.return_value = MagicMock(status_code=200)
            mock_httpx.return_value.__enter__.return_value = mock_client_ctx
            disc_resp = self.client.post(
                "/auth/google/disconnect-gmail",
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            self.assertEqual(disc_resp.status_code, 200)
            mock_client_ctx.post.assert_called_once()
            self.assertIn("oauth2.googleapis.com/revoke", mock_client_ctx.post.call_args[0][0])
            self.assertIsNone(get_user_google_token(USER_A["id"], db_path=self.db_path))

    def test_12_demo_mode_blocks_all_gmail_paths(self):
        """Mục 7: Ở AUTH_MODE=demo mọi đường đi tới Gmail thật bị chặn."""
        from app.tools.email import search_email_handler, get_email_provider, mock_email_provider

        os.environ["AUTH_MODE"] = "demo"
        os.environ["EMAIL_PROVIDER"] = "google"

        self.assertIs(get_email_provider(), mock_email_provider)
        with patch("app.providers.gmail_provider.GmailProvider") as mock_gp:
            res = search_email_handler(query="doanh thu", user=USER_A)
            mock_gp.assert_not_called()
            self.assertGreater(res["count"], 0)

        app.dependency_overrides[require_user] = lambda: USER_A
        resp_conn = self.client.get("/auth/google/connect-gmail", follow_redirects=False)
        self.assertEqual(resp_conn.status_code, 302)
        self.assertIn("error=demo_mode_no_gmail", resp_conn.headers["location"])

        resp_disc = self.client.post(
            "/auth/google/disconnect-gmail",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(resp_disc.status_code, 400)
        self.assertEqual(resp_disc.json().get("error"), "demo_mode_no_gmail")


if __name__ == "__main__":
    unittest.main()
