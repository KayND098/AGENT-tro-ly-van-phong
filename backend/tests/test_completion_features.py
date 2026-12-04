"""
backend/tests/test_completion_features.py
Kiểm thử toàn diện các tính năng hoàn thiện & bản vá an toàn:
1. Sinh lại dry-run preview (sample_rows_preview, affected_range) khi duyệt delete_rows kèm edited_args.
2. Kiểm định chặt schema & miền giá trị của edited_args cho tất cả tool confirm.
3. Khóa nguyên tử 2 pha chống deadlock SQLite khi tool thực thi ghi DB (như refresh token).
4. Ngoại lệ ngoài dự kiến trong tool -> chuyển FAILED, ghi audit, không treo ở PROCESSING.
5. Bảo vệ CSRF trên /actions/{id}/approve và /actions/{id}/reject.
6. Kịch bản FakeLLM cho create_event, update_cells, read_range và bảo toàn list_events.
7. Sheet mẫu 'Khách hàng' (theo README) và bảo toàn Cc trong mock/demo send_email.
"""
import copy
import os
import tempfile
import unittest
from fastapi import HTTPException
from starlette.requests import Request

from app.agent.loop import AgentLoop
from app.agent.llm import FakeLLM
from app.confirm.service import (
    ActionAlreadyProcessedError,
    ConfirmService,
    ValidationError,
    confirm_service,
)
from app.db import get_connection, init_db
from app.main import ApproveRequest, RejectRequest, approve_action, reject_action
from app.tools import calendar, email, sheets
from app.tools.registry import RiskLevel, registry


def _make_request(headers: dict) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/actions/test/approve",
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()],
    }
    return Request(scope)


class TestCompletionFeatures(unittest.TestCase):
    def setUp(self):
        self.orig_env = {
            k: os.environ.get(k)
            for k in ("DATABASE_PATH", "LLM_PROVIDER", "EMAIL_PROVIDER", "AUTH_MODE", "APP_BASE_URL")
        }
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "completion_test.db")
        os.environ["DATABASE_PATH"] = self.db_path
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["EMAIL_PROVIDER"] = "mock"
        os.environ["AUTH_MODE"] = "google"
        os.environ["APP_BASE_URL"] = "http://localhost:5173"

        init_db(self.db_path)
        self.orig_confirm_db = confirm_service.db_path
        confirm_service.db_path = self.db_path
        self.service = ConfirmService(db_path=self.db_path)

        # Snapshot dữ liệu in-memory để cô lập test
        self.orig_sheets = copy.deepcopy(sheets.sheets_provider.sheets)
        self.orig_events = copy.deepcopy(calendar.calendar_provider.events)
        self.orig_sent_len = len(email.mock_email_provider.sent)

    def tearDown(self):
        confirm_service.db_path = self.orig_confirm_db
        sheets.sheets_provider.sheets = self.orig_sheets
        calendar.calendar_provider.events = self.orig_events
        del email.mock_email_provider.sent[self.orig_sent_len:]
        # Dọn tool tạm nếu có
        for tmp_name in ("_test_db_write_tool", "_test_crash_tool"):
            registry._tools.pop(tmp_name, None)
        self.temp_dir.cleanup()
        for k, v in self.orig_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def test_1_delete_rows_edited_args_regenerates_preview_and_sample_rows(self):
        """Duyệt delete_rows với edited_args phải sinh lại preview & sample_rows_preview đúng dữ liệu thực."""
        action = self.service.create_pending_action(
            tool_name="delete_rows",
            args={"sheet_name": "Doanh thu", "count": 5},
            risk_level=RiskLevel.CONFIRM,
            user_id=10,
        )
        self.assertEqual(action["preview"]["sheet_name"], "Doanh thu")

        edited = {"sheet_name": "Khách hàng", "count": 2}
        approved = self.service.approve_action(action["id"], edited_args=edited, user_id=10)

        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["preview"]["sheet_name"], "Khách hàng")
        self.assertEqual(approved["preview"]["target_count"], 2)
        self.assertEqual(approved["preview"]["affected_range"], "Hàng 2 đến Hàng 3")
        self.assertEqual(len(approved["preview"]["sample_rows_preview"]), 2)
        self.assertEqual(approved["preview"]["sample_rows_preview"][0][0], "KH001")
        self.assertEqual(approved["result"]["deleted_count"], 2)

        # Kiểm tra preview đã được lưu lại trong SQLite
        stored = self.service.get_action(action["id"], user_id=10)
        self.assertEqual(stored["preview"]["sheet_name"], "Khách hàng")
        self.assertEqual(stored["preview"]["sample_rows_preview"][0][0], "KH001")

    def test_2_strict_validation_rejects_invalid_types_and_domain_values(self):
        """edited_args sai kiểu hoặc sai miền giá trị phải bị từ chối với ValidationError, giữ nguyên PENDING."""
        # delete_rows: count <= 0, sai kiểu, sheet rỗng
        a_del = self.service.create_pending_action(
            tool_name="delete_rows",
            args={"sheet_name": "Doanh thu", "count": 3},
            user_id=10,
        )
        for bad in (
            {"sheet_name": "Doanh thu", "count": 0},
            {"sheet_name": "Doanh thu", "count": -5},
            {"sheet_name": "Doanh thu", "count": "ba"},
            {"sheet_name": "   ", "count": 2},
        ):
            with self.assertRaises(ValidationError):
                self.service.approve_action(a_del["id"], edited_args=bad, user_id=10)
        self.assertEqual(self.service.get_action(a_del["id"], user_id=10)["status"], "PENDING")

        # create_event: title rỗng, attendees sai kiểu
        a_evt = self.service.create_pending_action(
            tool_name="create_event",
            args={"title": "Họp", "start_time": "2026-12-04 09:00:00", "end_time": "2026-12-04 10:00:00"},
            user_id=10,
        )
        for bad in (
            {"title": "  ", "start_time": "2026-12-04 09:00:00", "end_time": "2026-12-04 10:00:00"},
            {"title": "Họp", "start_time": "2026-12-04 09:00:00", "end_time": "2026-12-04 10:00:00", "attendees": "a@b.com"},
        ):
            with self.assertRaises(ValidationError):
                self.service.approve_action(a_evt["id"], edited_args=bad, user_id=10)

        # update_cells: values rỗng hoặc không phải mảng 2 chiều
        a_upd = self.service.create_pending_action(
            tool_name="update_cells",
            args={"sheet_name": "Doanh thu", "range_name": "A2:D2", "values": [["A", "B"]]},
            user_id=10,
        )
        for bad in (
            {"sheet_name": "Doanh thu", "range_name": "A2:D2", "values": []},
            {"sheet_name": "Doanh thu", "range_name": "A2:D2", "values": ["not-2d"]},
            {"sheet_name": "Doanh thu", "range_name": "  ", "values": [["A"]]},
        ):
            with self.assertRaises(ValidationError):
                self.service.approve_action(a_upd["id"], edited_args=bad, user_id=10)

    def test_3_two_phase_lock_allows_db_writes_inside_tool_without_deadlock(self):
        """Tool ghi SQLite trên kết nối khác khi approve KHÔNG bị database is locked (deadlock)."""
        calls = {"count": 0}

        def db_writing_handler(note: str):
            calls["count"] += 1
            with get_connection(self.db_path) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS _lock_probe (note TEXT)")
                conn.execute("INSERT INTO _lock_probe (note) VALUES (?)", (note,))
                conn.commit()
            return {"success": True, "note": note}

        registry.register(
            name="_test_db_write_tool",
            description="Test tool ghi DB",
            risk_level=RiskLevel.CONFIRM,
            parameters={"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]},
            execute_fn=db_writing_handler,
        )

        action = self.service.create_pending_action(
            tool_name="_test_db_write_tool",
            args={"note": "ok"},
            user_id=10,
        )
        res = self.service.approve_action(action["id"], user_id=10)
        self.assertEqual(res["status"], "APPROVED")
        self.assertEqual(calls["count"], 1)

        # Duyệt lần 2 vẫn bị chặn idempotent
        with self.assertRaises(ActionAlreadyProcessedError):
            self.service.approve_action(action["id"], user_id=10)
        self.assertEqual(calls["count"], 1)

    def test_4_tool_exception_marks_failed_not_stuck_in_processing(self):
        """Ngoại lệ bất ngờ khi thực thi tool -> chuyển FAILED, ghi audit, không treo ở PROCESSING."""
        def crash_handler(x: str):
            raise ValueError(f"Simulated crash: {x}")

        registry.register(
            name="_test_crash_tool",
            description="Test tool lỗi",
            risk_level=RiskLevel.CONFIRM,
            parameters={"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
            execute_fn=crash_handler,
        )

        action = self.service.create_pending_action(
            tool_name="_test_crash_tool",
            args={"x": "boom"},
            user_id=10,
        )
        with self.assertRaises(RuntimeError):
            self.service.approve_action(action["id"], user_id=10)

        stored = self.service.get_action(action["id"], user_id=10)
        self.assertEqual(stored["status"], "FAILED")
        self.assertEqual(stored["result"]["error"], "execution_error")

        with self.assertRaises(ActionAlreadyProcessedError) as ctx:
            self.service.approve_action(action["id"], user_id=10)
        self.assertEqual(ctx.exception.status, "FAILED")

    def test_5_csrf_enforced_on_approve_and_reject_endpoints(self):
        """POST /actions/{id}/approve và /reject từ chối 403 khi thiếu X-Requested-With hoặc sai Origin."""
        user = {"id": 10, "email": "alice@company.com"}
        action = self.service.create_pending_action(
            tool_name="send_email",
            args={"to": "minh@company.com", "subject": "Hi", "body": "Body"},
            user_id=10,
        )

        # Thiếu X-Requested-With -> 403
        with self.assertRaises(HTTPException) as ctx1:
            approve_action(action["id"], ApproveRequest(), _user=user, req=_make_request({}))
        self.assertEqual(ctx1.exception.status_code, 403)

        # Sai Origin -> 403
        with self.assertRaises(HTTPException) as ctx2:
            reject_action(
                action["id"],
                RejectRequest(reason="test"),
                _user=user,
                req=_make_request({"X-Requested-With": "XMLHttpRequest", "Origin": "https://evil.example"}),
            )
        self.assertEqual(ctx2.exception.status_code, 403)

        # Header hợp lệ -> duyệt thành công
        ok = approve_action(
            action["id"],
            ApproveRequest(),
            _user=user,
            req=_make_request({"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost:5173"}),
        )
        self.assertTrue(ok["success"])
        self.assertEqual(ok["action"]["status"], "APPROVED")

    def test_6_fake_llm_create_event_update_cells_read_range_and_list_events(self):
        """FakeLLM nhận diện create_event, update_cells (confirm), read_range & list_events (read)."""
        loop = AgentLoop(llm=FakeLLM(), confirm_svc=self.service)
        user = {"id": 10, "email": "alice@company.com"}

        # 6a. create_event -> confirm_required, chưa tạo sự kiện thật
        events_before = len(calendar.calendar_provider.events)
        r_evt = loop.run([{"role": "user", "content": "tạo lịch họp nhóm vào 14h ngày mai với Minh"}], user=user)
        self.assertEqual(r_evt["type"], "confirm_required")
        self.assertEqual(r_evt["tool_name"], "create_event")
        self.assertEqual(len(calendar.calendar_provider.events), events_before)

        # Duyệt kèm edited_args -> tạo sự kiện mới với giá trị đã sửa
        approved_evt = self.service.approve_action(
            r_evt["pending_action"]["id"],
            edited_args={
                "title": "Họp kế hoạch Q4",
                "start_time": "2026-12-05 14:00:00",
                "end_time": "2026-12-05 15:30:00",
                "attendees": ["minh.nguyen@company.com", "lan.tran@company.com"],
            },
            user_id=10,
        )
        self.assertEqual(approved_evt["status"], "APPROVED")
        self.assertEqual(len(calendar.calendar_provider.events), events_before + 1)
        self.assertEqual(calendar.calendar_provider.events[-1]["title"], "Họp kế hoạch Q4")

        # 6b. xem lịch họp -> vẫn gọi list_events (không bị nhầm sang create_event)
        r_list = loop.run([{"role": "user", "content": "xem lịch họp hôm nay"}], user=user)
        self.assertEqual(r_list["type"], "tool_executed")
        self.assertEqual(r_list["tool_name"], "list_events")

        # 6c. update_cells -> confirm_required kèm dry-run preview
        r_upd = loop.run([{"role": "user", "content": "cập nhật sheet Doanh thu vùng A2:D2"}], user=user)
        self.assertEqual(r_upd["type"], "confirm_required")
        self.assertEqual(r_upd["tool_name"], "update_cells")
        self.assertEqual(r_upd["pending_action"]["preview"]["action_type"], "update_cells")
        self.assertEqual(r_upd["pending_action"]["preview"]["range_name"], "A2:D2")

        approved_upd = self.service.approve_action(
            r_upd["pending_action"]["id"],
            edited_args={"sheet_name": "Doanh thu", "range_name": "A2:C2", "values": [["DH001", "Alpha", "20000000"]]},
            user_id=10,
        )
        self.assertEqual(approved_upd["status"], "APPROVED")
        self.assertEqual(approved_upd["preview"]["range_name"], "A2:C2")

        # 6d. read_range -> chạy ngay
        r_read = loop.run([{"role": "user", "content": "đọc sheet Khách hàng"}], user=user)
        self.assertEqual(r_read["type"], "tool_executed")
        self.assertEqual(r_read["tool_name"], "read_range")
        self.assertGreater(len(r_read["result"]["values"]), 1)

    def test_7_readme_khach_hang_delete_and_mock_email_preserves_cc(self):
        """Kịch bản README 'Xóa 3 dòng sheet Khách hàng' thành công; mock send_email giữ nguyên Cc."""
        loop = AgentLoop(llm=FakeLLM(), confirm_svc=self.service)
        user = {"id": 10, "email": "alice@company.com"}

        r_del = loop.run([{"role": "user", "content": "Xóa 3 dòng sheet Khách hàng"}], user=user)
        self.assertEqual(r_del["type"], "confirm_required")
        self.assertEqual(r_del["pending_action"]["preview"]["sheet_name"], "Khách hàng")
        self.assertGreater(len(r_del["pending_action"]["preview"]["sample_rows_preview"]), 0)

        res_del = self.service.approve_action(r_del["pending_action"]["id"], user_id=10)
        self.assertEqual(res_del["status"], "APPROVED")
        self.assertEqual(res_del["result"]["deleted_count"], 3)

        # Mock email giữ nguyên Cc khi duyệt kèm edited_args
        a_mail = self.service.create_pending_action(
            tool_name="send_email",
            args={"to": "minh@company.com", "subject": "Test", "body": "Body"},
            user_id=10,
        )
        res_mail = self.service.approve_action(
            a_mail["id"],
            edited_args={
                "to": "minh@company.com",
                "cc": "lan@company.com",
                "subject": "Đã sửa",
                "body": "Nội dung",
            },
            user_id=10,
        )
        self.assertEqual(res_mail["status"], "APPROVED")
        self.assertEqual(res_mail["result"]["cc"], "lan@company.com")
        self.assertEqual(email.mock_email_provider.sent[-1]["cc"], "lan@company.com")


if __name__ == "__main__":
    unittest.main()
