"""
backend/tests/test_google_workspace_providers.py
Kiểm thử Tính năng 3/3: Google Calendar API, Google Sheets API, Gmail Drafts thật
qua OAuth Incremental Authorization (mock 100%, không gọi mạng thật).
"""
import json
import os
import secrets
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException, Response
from starlette.requests import Request

from app.agent.llm import FakeLLM
from app.agent.loop import AgentLoop
from app.auth.config import (
    CALENDAR_EVENTS_SCOPE,
    GMAIL_COMPOSE_SCOPE,
    GMAIL_READONLY_SCOPE,
    SHEETS_SCOPE,
)
from app.auth.db_auth import (
    create_session,
    get_user_google_token,
    init_auth_tables,
    upsert_user,
    upsert_user_google_token,
)
from app.auth.router import (
    connect_calendar_post,
    connect_sheets_post,
    enable_drafts_post,
    google_callback,
    me,
)
from app.auth.state_store import _lock, _store, create_state
from app.confirm.service import ActionAlreadyProcessedError, ConfirmService, confirm_service
from app.db import init_db
from app.providers.calendar_provider import GoogleCalendarProvider, _to_rfc3339
from app.providers.gmail_provider import GmailProvider
from app.providers.google_credentials import build_google_service
from app.providers.sheets_provider import GoogleSheetsProvider
from app.tools.calendar import list_events_handler
from app.tools.email import create_draft_handler
from app.tools.sheets import read_range_handler


def _make_req(headers: dict | None = None) -> Request:
    hdrs = headers if headers is not None else {"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost:5173"}
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/auth/google/connect-calendar",
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in hdrs.items()],
    }
    return Request(scope)


class TestGoogleWorkspaceProviders(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "workspace_test.db")
        self.fernet_key = Fernet.generate_key().decode()
        env_keys = (
            "DATABASE_PATH",
            "AUTH_MODE",
            "LLM_PROVIDER",
            "EMAIL_PROVIDER",
            "CALENDAR_PROVIDER",
            "SHEETS_PROVIDER",
            "GOOGLE_CALENDAR_ID",
            "GOOGLE_SHEETS_DEFAULT_ID",
            "APP_BASE_URL",
            "TOKEN_ENCRYPTION_KEY",
            "APP_TIMEZONE_OFFSET",
        )
        self.orig_env = {k: os.environ.get(k) for k in env_keys}
        os.environ["DATABASE_PATH"] = self.db_path
        os.environ["AUTH_MODE"] = "google"
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["EMAIL_PROVIDER"] = "google"
        os.environ["CALENDAR_PROVIDER"] = "google"
        os.environ["SHEETS_PROVIDER"] = "google"
        os.environ["GOOGLE_CALENDAR_ID"] = "primary"
        os.environ["GOOGLE_SHEETS_DEFAULT_ID"] = "spreadsheet_abc_123"
        os.environ["APP_BASE_URL"] = "http://localhost:5173"
        os.environ["TOKEN_ENCRYPTION_KEY"] = self.fernet_key
        os.environ["APP_TIMEZONE_OFFSET"] = "+07:00"

        init_db(self.db_path)
        init_auth_tables(self.db_path)
        self.orig_confirm_db = confirm_service.db_path
        confirm_service.db_path = self.db_path
        self.svc = ConfirmService(db_path=self.db_path)

        self.user_a = upsert_user("sub_ws_a", "alice@company.com", "Alice", None, db_path=self.db_path)
        self.user_b = upsert_user("sub_ws_b", "bob@company.com", "Bob", None, db_path=self.db_path)

    def tearDown(self):
        confirm_service.db_path = self.orig_confirm_db
        self.temp_dir.cleanup()
        for k, v in self.orig_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        with _lock:
            _store.clear()

    def _grant(self, user_id: int, scopes: str, expiry: str | None = None):
        upsert_user_google_token(
            user_id=user_id,
            access_token="ya29.ws_access_token",
            refresh_token="1//ws_refresh_token",
            scopes=scopes,
            expiry=expiry or (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            db_path=self.db_path,
        )

    def test_1_google_calendar_list_events_mapping_and_multiuser_isolation(self):
        """User A có quyền Calendar đọc được sự kiện thật; User B chưa kết nối bị calendar_not_connected."""
        self._grant(self.user_a["id"], CALENDAR_EVENTS_SCOPE)

        fake_service = MagicMock()
        fake_service.events.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "gcal_1",
                    "summary": "Họp chiến lược Q4",
                    "start": {"dateTime": "2026-12-05T09:00:00+07:00"},
                    "end": {"dateTime": "2026-12-05T10:00:00+07:00"},
                    "attendees": [{"email": "alice@company.com"}],
                    "htmlLink": "https://calendar.google.com/event?eid=1",
                }
            ]
        }

        with patch.object(GoogleCalendarProvider, "_get_service", return_value=fake_service):
            res_a = list_events_handler(query="chiến lược", user=self.user_a)
            self.assertEqual(res_a["provider"], "google")
            self.assertEqual(res_a["count"], 1)
            self.assertEqual(res_a["events"][0]["title"], "Họp chiến lược Q4")
            self.assertEqual(res_a["events"][0]["attendees"], ["alice@company.com"])

            res_b = list_events_handler(query="chiến lược", user=self.user_b)
            self.assertEqual(res_b["count"], 0)
            self.assertEqual(res_b["error"], "calendar_not_connected")

    def test_2_google_calendar_create_event_requires_confirm_and_executes_once(self):
        """create_event KHÔNG gọi Calendar API trước khi duyệt; sau khi duyệt gọi insert 1 lần với RFC3339."""
        self._grant(self.user_a["id"], CALENDAR_EVENTS_SCOPE)
        loop = AgentLoop(llm=FakeLLM(), confirm_svc=self.svc)

        fake_service = MagicMock()
        fake_service.events.return_value.insert.return_value.execute.return_value = {
            "id": "gcal_created_99",
            "summary": "Họp nhóm",
            "start": {"dateTime": "2026-12-06T14:00:00+07:00"},
            "end": {"dateTime": "2026-12-06T15:00:00+07:00"},
            "htmlLink": "https://calendar.google.com/event?eid=99",
        }

        with patch.object(GoogleCalendarProvider, "_get_service", return_value=fake_service):
            r = loop.run([{"role": "user", "content": "tạo lịch họp nhóm lúc 14h ngày 2026-12-06 với Minh"}], user=self.user_a)
            self.assertEqual(r["type"], "confirm_required")
            self.assertEqual(r["pending_action"]["preview"]["provider"], "google")
            fake_service.events.return_value.insert.assert_not_called()

            approved = self.svc.approve_action(r["pending_action"]["id"], user_id=self.user_a["id"])
            self.assertEqual(approved["status"], "APPROVED")
            self.assertEqual(approved["result"]["provider"], "google")
            self.assertEqual(approved["result"]["event"]["id"], "gcal_created_99")
            fake_service.events.return_value.insert.assert_called_once()
            sent_body = fake_service.events.return_value.insert.call_args.kwargs["body"]
            self.assertTrue(sent_body["start"]["dateTime"].endswith("+07:00"))

            # Duyệt lần 2 -> chặn idempotent
            with self.assertRaises(ActionAlreadyProcessedError):
                self.svc.approve_action(r["pending_action"]["id"], user_id=self.user_a["id"])
            fake_service.events.return_value.insert.assert_called_once()

        self.assertEqual(_to_rfc3339("2026-12-06 09:30:00"), "2026-12-06T09:30:00+07:00")

    def test_3_google_sheets_read_dry_run_delete_and_confirm_execution(self):
        """Sheets: read_range đọc thật; delete_rows dry-run đọc mẫu, KHÔNG gọi batchUpdate trước khi duyệt."""
        self._grant(self.user_a["id"], SHEETS_SCOPE)

        fake_service = MagicMock()
        fake_service.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
            "values": [
                ["Mã", "Tên"],
                ["KH1", "Alpha"],
                ["KH2", "Beta"],
                ["KH3", "Gamma"],
            ]
        }
        fake_service.spreadsheets.return_value.get.return_value.execute.return_value = {
            "sheets": [{"properties": {"sheetId": 42, "title": "Khách hàng"}}]
        }
        fake_service.spreadsheets.return_value.batchUpdate.return_value.execute.return_value = {}

        with patch.object(GoogleSheetsProvider, "_get_service", return_value=fake_service):
            read_res = read_range_handler(sheet_name="Khách hàng", range_name="A1:B5", user=self.user_a)
            self.assertEqual(read_res["provider"], "google")
            self.assertEqual(len(read_res["values"]), 4)

            action = self.svc.create_pending_action(
                tool_name="delete_rows",
                args={"sheet_name": "Khách hàng", "count": 2},
                user_id=self.user_a["id"],
            )
            self.assertEqual(action["preview"]["provider"], "google")
            self.assertEqual(len(action["preview"]["sample_rows_preview"]), 2)
            fake_service.spreadsheets.return_value.batchUpdate.assert_not_called()

            approved = self.svc.approve_action(action["id"], user_id=self.user_a["id"])
            self.assertEqual(approved["status"], "APPROVED")
            self.assertEqual(approved["result"]["deleted_count"], 2)
            fake_service.spreadsheets.return_value.batchUpdate.assert_called_once()
            req_body = fake_service.spreadsheets.return_value.batchUpdate.call_args.kwargs["body"]
            self.assertEqual(req_body["requests"][0]["deleteDimension"]["range"]["sheetId"], 42)
            self.assertEqual(req_body["requests"][0]["deleteDimension"]["range"]["endIndex"], 3)

    def test_4_google_sheets_update_cells_safety_caps_and_missing_guards(self):
        """update_cells gọi values().update; vượt 100 dòng bị chặn; thiếu scope/spreadsheet_id báo lỗi rõ."""
        self._grant(self.user_a["id"], SHEETS_SCOPE)
        fake_service = MagicMock()
        fake_service.spreadsheets.return_value.values.return_value.update.return_value.execute.return_value = {
            "updatedRows": 1,
            "updatedCells": 3,
        }

        with patch.object(GoogleSheetsProvider, "_get_service", return_value=fake_service):
            a_upd = self.svc.create_pending_action(
                tool_name="update_cells",
                args={"sheet_name": "Doanh thu", "range_name": "A2:C2", "values": [["DH1", "Alpha", "100"]]},
                user_id=self.user_a["id"],
            )
            res = self.svc.approve_action(a_upd["id"], user_id=self.user_a["id"])
            self.assertEqual(res["status"], "APPROVED")
            self.assertEqual(res["result"]["updated_cells"], 3)

            # Quá giới hạn an toàn 100 dòng -> FAILED, không gọi API
            a_big = self.svc.create_pending_action(
                tool_name="delete_rows",
                args={"sheet_name": "Doanh thu", "count": 150},
                user_id=self.user_a["id"],
            )
            res_big = self.svc.approve_action(a_big["id"], user_id=self.user_a["id"])
            self.assertEqual(res_big["status"], "FAILED")
            self.assertEqual(res_big["result"]["error"], "too_many_rows")

        # Thiếu GOOGLE_SHEETS_DEFAULT_ID -> spreadsheet_id_missing
        os.environ["GOOGLE_SHEETS_DEFAULT_ID"] = ""
        r_missing_id = read_range_handler(sheet_name="Doanh thu", user=self.user_a)
        self.assertEqual(r_missing_id["error"], "spreadsheet_id_missing")

        # User B chưa có scope SHEETS_SCOPE -> sheets_not_connected
        os.environ["GOOGLE_SHEETS_DEFAULT_ID"] = "spreadsheet_abc_123"
        r_no_scope = read_range_handler(sheet_name="Doanh thu", user=self.user_b)
        self.assertEqual(r_no_scope["error"], "sheets_not_connected")

    def test_5_gmail_create_draft_real_api_and_scope_guard(self):
        """create_draft với EMAIL_PROVIDER=google yêu cầu gmail.compose và gọi Gmail drafts().create()."""
        # Chỉ có gmail.readonly -> gmail_draft_scope_missing
        self._grant(self.user_a["id"], GMAIL_READONLY_SCOPE)
        r_missing = create_draft_handler(to="bob@company.com", subject="Nháp", body="Nội dung", user=self.user_a)
        self.assertFalse(r_missing["success"])
        self.assertEqual(r_missing["error"], "gmail_draft_scope_missing")

        # Có gmail.compose -> gọi drafts().create()
        self._grant(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_COMPOSE_SCOPE}")
        fake_service = MagicMock()
        fake_service.users.return_value.drafts.return_value.create.return_value.execute.return_value = {
            "id": "draft_gmail_777",
            "message": {"id": "msg_draft_777"},
        }
        with patch.object(GmailProvider, "_get_service", return_value=fake_service):
            r_ok = create_draft_handler(to="bob@company.com", subject="Nháp tiếng Việt", body="Chào Bob", user=self.user_a)
            self.assertTrue(r_ok["success"])
            self.assertEqual(r_ok["provider"], "google")
            self.assertEqual(r_ok["draft_id"], "draft_gmail_777")
            fake_service.users.return_value.drafts.return_value.create.assert_called_once()

    def test_6_incremental_oauth_routes_callback_merge_scopes_and_csrf(self):
        """POST connect-calendar/sheets/enable-drafts kiểm tra CSRF; callback gộp scope bảo toàn quyền cũ."""
        self._grant(self.user_a["id"], GMAIL_READONLY_SCOPE)

        # Thiếu CSRF -> 403
        for fn in (connect_calendar_post, connect_sheets_post, enable_drafts_post):
            with self.assertRaises(HTTPException) as ctx:
                fn(_make_req(headers={}), user=self.user_a)
            self.assertEqual(ctx.exception.status_code, 403)

        mock_client_path = MagicMock()
        mock_client_path.exists.return_value = True
        mock_client_path.read_text.return_value = '{"web":{"client_id":"cid","client_secret":"csec"}}'
        mock_flow = MagicMock()
        mock_flow.code_verifier = "pkce_verifier_ws_123"
        mock_flow.authorization_url.return_value = ("https://accounts.google.com/o/oauth2/auth?ws=1", "st")

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow):
            r_cal = connect_calendar_post(_make_req(), user=self.user_a)
            self.assertEqual(r_cal.status_code, 200)
            self.assertIn("auth_url", json.loads(r_cal.body))

            r_sh = connect_sheets_post(_make_req(), user=self.user_a)
            self.assertEqual(r_sh.status_code, 200)

            r_dr = enable_drafts_post(_make_req(), user=self.user_a)
            self.assertEqual(r_dr.status_code, 200)

        # Callback connect_calendar -> gộp CALENDAR_EVENTS_SCOPE cùng GMAIL_READONLY_SCOPE
        sess_tok = create_session(self.user_a["id"], 1, db_path=self.db_path)
        nonce = secrets.token_urlsafe(16)
        state, _, _ = create_state(nonce=nonce, purpose="connect_calendar", user_id=self.user_a["id"])
        mock_creds = MagicMock()
        mock_creds.id_token = "id_tok"
        mock_creds.token = "ya29.cal_tok"
        mock_creds.refresh_token = None
        mock_creds.token_uri = "https://oauth2.googleapis.com/token"
        mock_creds.scopes = ["openid", CALENDAR_EVENTS_SCOPE]
        mock_creds.expiry = None
        mock_flow.credentials = mock_creds

        with patch("app.auth.router.get_web_client_file", return_value=mock_client_path), \
             patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file", return_value=mock_flow), \
             patch("google.oauth2.id_token.verify_oauth2_token", return_value={"sub": "sub_ws_a", "email": "alice@company.com", "nonce": nonce}):
            cb = google_callback(request=_make_req(), state=state, code="code_cal", session_id=sess_tok)
            self.assertEqual(cb.status_code, 302)
            self.assertIn("calendar_connected=1", cb.headers["location"])

        tok = get_user_google_token(self.user_a["id"], db_path=self.db_path)
        self.assertIn(GMAIL_READONLY_SCOPE, tok["scopes"])
        self.assertIn(CALENDAR_EVENTS_SCOPE, tok["scopes"])

    def test_7_auth_me_reports_workspace_flags_without_leaking_tokens(self):
        """GET /auth/me trả đúng cờ workspace và gmail.can_draft, tuyệt đối không lộ token."""
        self._grant(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {GMAIL_COMPOSE_SCOPE} {CALENDAR_EVENTS_SCOPE}")
        data = me(response=Response(), session_id=None, user=self.user_a)

        self.assertTrue(data["gmail"]["can_read"])
        self.assertTrue(data["gmail"]["can_draft"])
        self.assertFalse(data["gmail"]["can_send"])
        self.assertTrue(data["workspace"]["calendar_connected"])
        self.assertFalse(data["workspace"]["sheets_connected"])
        self.assertEqual(data["workspace"]["providers"]["calendar"], "google")
        self.assertEqual(data["workspace"]["providers"]["sheets"], "google")
        self.assertNotIn("access_token", str(data))
        self.assertNotIn("refresh_token", str(data))

    def test_8_demo_mode_forces_mock_for_all_workspace_services_and_blocks_oauth(self):
        """AUTH_MODE=demo ép mock toàn bộ Calendar, Sheets, Gmail Drafts và chặn POST connect."""
        os.environ["AUTH_MODE"] = "demo"
        os.environ["EMAIL_PROVIDER"] = "google"
        os.environ["CALENDAR_PROVIDER"] = "google"
        os.environ["SHEETS_PROVIDER"] = "google"

        with patch.object(GoogleCalendarProvider, "_get_service") as mock_cal, \
             patch.object(GoogleSheetsProvider, "_get_service") as mock_sh, \
             patch.object(GmailProvider, "_get_service") as mock_gm:
            ev = list_events_handler(user=self.user_a)
            self.assertEqual(ev["provider"], "mock")
            self.assertGreater(ev["count"], 0)

            sh = read_range_handler(sheet_name="Doanh thu", user=self.user_a)
            self.assertEqual(sh["provider"], "mock")

            dr = create_draft_handler(to="bob@company.com", subject="Demo", body="Body", user=self.user_a)
            self.assertTrue(dr["success"])
            self.assertIn("draft_", dr["draft_id"])

            mock_cal.assert_not_called()
            mock_sh.assert_not_called()
            mock_gm.assert_not_called()

        for fn in (connect_calendar_post, connect_sheets_post, enable_drafts_post):
            resp = fn(_make_req(), user=self.user_a)
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(json.loads(resp.body)["error"], "demo_mode_no_gmail")

        me_demo = me(response=Response(), session_id=None, user=self.user_a)
        self.assertTrue(me_demo["demo_mode"])
        self.assertFalse(me_demo["workspace"]["calendar_connected"])
        self.assertFalse(me_demo["workspace"]["sheets_connected"])
        self.assertEqual(me_demo["workspace"]["providers"]["calendar"], "mock")

    def test_9_shared_google_credentials_auto_refreshes_expired_token(self):
        """build_google_service tự làm mới token hết hạn và cập nhật lại bảng user_google_tokens."""
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self._grant(self.user_a["id"], f"{GMAIL_READONLY_SCOPE} {CALENDAR_EVENTS_SCOPE}", expiry=past)
        token_data = get_user_google_token(self.user_a["id"], db_path=self.db_path)

        future = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(tzinfo=None)
        mock_creds = MagicMock()
        mock_creds.expired = True
        mock_creds.refresh_token = "1//ws_refresh_token"
        mock_creds.token = "ya29.ws_access_token"
        mock_creds.token_uri = "https://oauth2.googleapis.com/token"
        mock_creds.client_id = "cid"
        mock_creds.scopes = [GMAIL_READONLY_SCOPE, CALENDAR_EVENTS_SCOPE]
        mock_creds.valid = True

        def fake_refresh(_req):
            mock_creds.token = "ya29.brand_new_refreshed_ws"
            mock_creds.expiry = future

        mock_creds.refresh.side_effect = fake_refresh

        with patch("google.oauth2.credentials.Credentials", return_value=mock_creds), \
             patch("googleapiclient.discovery.build", return_value=MagicMock()) as mock_build:
            svc = build_google_service("calendar", "v3", token_data, user_id=self.user_a["id"])
            self.assertIsNotNone(svc)
            mock_creds.refresh.assert_called_once()
            mock_build.assert_called_once_with("calendar", "v3", credentials=mock_creds)

        updated = get_user_google_token(self.user_a["id"], db_path=self.db_path)
        self.assertEqual(updated["access_token"], "ya29.brand_new_refreshed_ws")
        self.assertIn(CALENDAR_EVENTS_SCOPE, updated["scopes"])


if __name__ == "__main__":
    unittest.main()
