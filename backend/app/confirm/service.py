import uuid
import json
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List

from ..db import get_connection, record_audit_log, get_db_path
from ..tools.registry import registry, RiskLevel

class ActionNotFoundError(Exception):
    pass

class ActionExpiredError(Exception):
    pass

class ActionAlreadyProcessedError(Exception):
    def __init__(self, message: str, status: str, result: Optional[Any] = None):
        super().__init__(message)
        self.status = status
        self.result = result

class ValidationError(Exception):
    pass

class ConfirmService:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path

    def _resolve_user(self, user_id: Optional[int]) -> Optional[Dict[str, Any]]:
        if user_id is None:
            return None
        try:
            from ..auth.db_auth import get_user_by_id
            u = get_user_by_id(user_id, db_path=self.db_path)
            if u:
                return u
        except Exception:
            pass
        return {"id": user_id}

    def _sanitize_audit_args(self, tool_name: str, args: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if args is None:
            return None
        if tool_name == "send_email":
            return {k: v for k, v in args.items() if k != "body"}
        return args

    def _parse_row(self, row) -> Dict[str, Any]:
        data = dict(row)
        data["original_args"] = json.loads(data["original_args"]) if data["original_args"] else {}
        data["edited_args"] = json.loads(data["edited_args"]) if data.get("edited_args") else None
        data["preview"] = json.loads(data["preview"]) if data["preview"] else {}
        data["result"] = json.loads(data["result"]) if data.get("result") else None
        return data

    def _check_ownership(self, row, user_id: Optional[int], action_id: str, conn: Optional[Any] = None) -> None:
        """
        Kiểm tra quyền sở hữu của user đối với pending action.
        Nếu không khớp: rollback (nếu có conn), ghi audit log UNAUTHORIZED_ACCESS
        (không ghi nội dung) và raise ActionNotFoundError (trả 404, không dùng 403 để không lộ thẻ).
        """
        row_user_id = row["user_id"]
        is_unauthorized = False
        if user_id is not None and row_user_id != user_id:
            is_unauthorized = True
        elif user_id is None and row_user_id is not None:
            is_unauthorized = True

        if is_unauthorized:
            if conn:
                conn.rollback()
            record_audit_log(
                action_type="UNAUTHORIZED_ACCESS",
                tool_name=row["tool_name"],
                original_args={},
                status="REJECTED",
                action_id=action_id,
                user_id=user_id,
                result={"error": "unauthorized_access"},
                db_path=self.db_path,
            )
            raise ActionNotFoundError(f"Không tìm thấy Pending Action với id: {action_id}")

    def create_pending_action(
        self,
        tool_name: str,
        args: Dict[str, Any],
        risk_level: RiskLevel = RiskLevel.CONFIRM,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        from ..db import init_db as _init_db
        _init_db(self.db_path)  # idempotent: CREATE TABLE IF NOT EXISTS
        tool = registry.get(tool_name)
        if not tool:
            raise ValueError(f"Tool '{tool_name}' không tồn tại trong Registry.")

        # Sinh preview hoặc dry-run
        user_obj = self._resolve_user(user_id)
        preview_data = tool.preview(user=user_obj, **args)

        action_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=10)

        now_iso = now.isoformat()
        expires_iso = expires_at.isoformat()

        with get_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO pending_actions (
                    id, user_id, tool_name, original_args, edited_args, preview,
                    risk_level, status, result, created_at, expires_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action_id,
                    user_id,
                    tool_name,
                    json.dumps(args, ensure_ascii=False),
                    None,
                    json.dumps(preview_data, ensure_ascii=False),
                    risk_level.value if isinstance(risk_level, RiskLevel) else risk_level,
                    "PENDING",
                    None,
                    now_iso,
                    expires_iso,
                    now_iso,
                ),
            )
            conn.commit()

        audit_preview = self._sanitize_audit_args(tool_name, preview_data)
        record_audit_log(
            action_type="PENDING_CREATED",
            tool_name=tool_name,
            original_args=self._sanitize_audit_args(tool_name, args) or {},
            status="PENDING",
            action_id=action_id,
            user_id=user_id,
            result={"preview": audit_preview, "expires_at": expires_iso},
            db_path=self.db_path,
        )

        return {
            "id": action_id,
            "user_id": user_id,
            "tool_name": tool_name,
            "original_args": args,
            "edited_args": None,
            "preview": preview_data,
            "risk_level": risk_level.value if isinstance(risk_level, RiskLevel) else risk_level,
            "status": "PENDING",
            "result": None,
            "created_at": now_iso,
            "expires_at": expires_iso,
            "updated_at": now_iso,
        }

    def get_action(self, action_id: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        with get_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pending_actions WHERE id = ?", (action_id,))
            row = cursor.fetchone()
            if not row:
                raise ActionNotFoundError(f"Không tìm thấy Pending Action với id: {action_id}")

            self._check_ownership(row, user_id, action_id)

            data = self._parse_row(row)

            # Kiểm tra hết hạn TTL 10 phút
            now = datetime.now(timezone.utc)
            expires_at = datetime.fromisoformat(data["expires_at"])
            if data["status"] == "PENDING" and now > expires_at:
                # Cập nhật thành EXPIRED
                cursor.execute(
                    "UPDATE pending_actions SET status = 'EXPIRED', updated_at = ? WHERE id = ?",
                    (now.isoformat(), action_id),
                )
                conn.commit()
                data["status"] = "EXPIRED"
                data["updated_at"] = now.isoformat()

                record_audit_log(
                    action_type="EXPIRED",
                    tool_name=data["tool_name"],
                    original_args=self._sanitize_audit_args(data["tool_name"], data["original_args"]) or {},
                    status="EXPIRED",
                    action_id=action_id,
                    user_id=data.get("user_id"),
                    db_path=self.db_path,
                )

            return data

    def list_pending_actions(self, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with get_connection(self.db_path) as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute("SELECT * FROM pending_actions WHERE user_id = ? ORDER BY created_at DESC", (user_id,))
            else:
                cursor.execute("SELECT * FROM pending_actions WHERE user_id IS NULL ORDER BY created_at DESC")
            rows = cursor.fetchall()

        results = []
        for r in rows:
            action = self.get_action(r["id"], user_id=user_id)
            if action["status"] == "PENDING":
                results.append(action)
        return results

    def _validate_args(self, tool_name: str, args: Dict[str, Any]) -> None:
        tool = registry.get(tool_name)
        if not tool:
            raise ValidationError(f"Tool '{tool_name}' không tồn tại.")
        is_valid, err_msg = tool.validate_args(args)
        if not is_valid:
            raise ValidationError(err_msg or f"Tham số không hợp lệ cho tool '{tool_name}'.")

        # Kiểm tra thêm ràng buộc ngữ nghĩa theo từng công cụ
        if tool_name == "delete_rows":
            if not str(args.get("sheet_name", "")).strip():
                raise ValidationError("Tên sheet không được để trống.")
            if int(args.get("count", 0)) <= 0:
                raise ValidationError("Số dòng cần xóa phải là số nguyên lớn hơn 0.")
        elif tool_name == "update_cells":
            if not str(args.get("sheet_name", "")).strip():
                raise ValidationError("Tên sheet không được để trống.")
            if not str(args.get("range_name", "")).strip():
                raise ValidationError("Dải ô (range_name) không được để trống.")
            values = args.get("values")
            if not isinstance(values, list) or len(values) == 0 or not all(isinstance(r, list) for r in values):
                raise ValidationError("Tham số 'values' phải là mảng 2 chiều không rỗng.")
        elif tool_name == "create_event":
            for field, label in (("title", "Tên sự kiện"), ("start_time", "Thời gian bắt đầu"), ("end_time", "Thời gian kết thúc")):
                if not str(args.get(field, "")).strip():
                    raise ValidationError(f"{label} không được để trống.")
            attendees = args.get("attendees")
            if attendees is not None and not all(isinstance(a, str) for a in attendees):
                raise ValidationError("Danh sách người tham dự (attendees) phải gồm các chuỗi email.")
        elif tool_name == "send_email":
            for field, label in (("to", "Người nhận"), ("subject", "Tiêu đề"), ("body", "Nội dung")):
                if not str(args.get(field, "")).strip():
                    raise ValidationError(f"{label} không được để trống.")

    def approve_action(
        self,
        action_id: str,
        edited_args: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        # Pha 1: Giao dịch ngắn BEGIN IMMEDIATE để kiểm tra quyền, TTL, validate
        # và chuyển trạng thái nguyên tử PENDING -> PROCESSING (chống duyệt đúp, không giữ lock khi gọi tool/network/DB).
        with get_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT * FROM pending_actions WHERE id = ?", (action_id,))
            row = cursor.fetchone()
            if not row:
                conn.rollback()
                raise ActionNotFoundError(f"Không tìm thấy Pending Action với id: {action_id}")

            self._check_ownership(row, user_id, action_id, conn=conn)

            data = self._parse_row(row)

            # 1. Chống duyệt đúp (idempotent): nếu đã APPROVED
            if data["status"] == "APPROVED":
                conn.rollback()
                raise ActionAlreadyProcessedError(
                    f"Action '{action_id}' đã được duyệt trước đó.",
                    status="APPROVED",
                    result=data.get("result"),
                )

            # 2. Nếu đã REJECTED, FAILED hoặc đang PROCESSING
            if data["status"] in ("REJECTED", "FAILED", "PROCESSING"):
                conn.rollback()
                raise ActionAlreadyProcessedError(
                    f"Action '{action_id}' đã xử lý trước đó (trạng thái: {data['status']}).",
                    status=data["status"],
                    result=data.get("result"),
                )

            # 3. Kiểm tra TTL 10 phút
            expires_at = datetime.fromisoformat(data["expires_at"])
            if data["status"] == "EXPIRED" or now > expires_at:
                cursor.execute(
                    "UPDATE pending_actions SET status = 'EXPIRED', updated_at = ? WHERE id = ?",
                    (now_iso, action_id),
                )
                conn.commit()
                record_audit_log(
                    action_type="EXPIRED",
                    tool_name=data["tool_name"],
                    original_args=self._sanitize_audit_args(data["tool_name"], data["original_args"]) or {},
                    status="EXPIRED",
                    action_id=action_id,
                    user_id=data.get("user_id"),
                    db_path=self.db_path,
                )
                raise ActionExpiredError(f"Action '{action_id}' đã hết hạn sau 10 phút.")

            tool_name = data["tool_name"]
            tool = registry.get(tool_name)
            if not tool:
                conn.rollback()
                raise ValueError(f"Tool '{tool_name}' không tìm thấy trong Registry.")

            # Xác định tham số thực thi: ưu tiên edited_args nếu có
            if edited_args is not None:
                try:
                    self._validate_args(tool_name, edited_args)
                except ValidationError:
                    conn.rollback()
                    raise
                execution_args = edited_args
            else:
                execution_args = data["original_args"]

            # Đánh dấu PROCESSING nguyên tử và nhả khóa SQLite trước khi chạy tool
            cursor.execute(
                "UPDATE pending_actions SET status = 'PROCESSING', updated_at = ? WHERE id = ? AND status = 'PENDING'",
                (now_iso, action_id),
            )
            if cursor.rowcount == 0:
                conn.rollback()
                raise ActionAlreadyProcessedError(
                    f"Action '{action_id}' đang được xử lý bởi yêu cầu khác.",
                    status="PROCESSING",
                )
            conn.commit()

        # Pha 2: Thực thi ngoài giao dịch SQLite (tránh deadlock khi refresh token hoặc đếm audit)
        user_obj = self._resolve_user(user_id if user_id is not None else data.get("user_id"))

        # Sinh lại preview/dry-run khi có edited_args (trước khi execute để phản ánh đúng dữ liệu sắp tác động)
        updated_preview = data["preview"]
        if edited_args is not None:
            try:
                updated_preview = tool.preview(user=user_obj, **execution_args)
            except Exception:
                updated_preview = data["preview"]

        try:
            exec_result = tool.execute(user=user_obj, **execution_args)
        except Exception as e:
            err_payload = {"success": False, "error": "execution_error", "message": str(e)}
            fail_iso = datetime.now(timezone.utc).isoformat()
            with get_connection(self.db_path) as conn:
                conn.execute(
                    """
                    UPDATE pending_actions
                    SET status = 'FAILED',
                        edited_args = ?,
                        preview = ?,
                        result = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(edited_args, ensure_ascii=False) if edited_args is not None else None,
                        json.dumps(updated_preview, ensure_ascii=False),
                        json.dumps(err_payload, ensure_ascii=False),
                        fail_iso,
                        action_id,
                    ),
                )
                conn.commit()
            record_audit_log(
                action_type="APPROVED",
                tool_name=tool_name,
                original_args=self._sanitize_audit_args(tool_name, data["original_args"]) or {},
                edited_args=self._sanitize_audit_args(tool_name, edited_args),
                result=err_payload,
                status="FAILED",
                action_id=action_id,
                user_id=data.get("user_id"),
                db_path=self.db_path,
            )
            raise RuntimeError(f"Lỗi khi thực thi tool '{tool_name}': {str(e)}")

        is_failed = isinstance(exec_result, dict) and exec_result.get("success") is False
        new_status = "FAILED" if is_failed else "APPROVED"
        audit_status = "FAILED" if is_failed else "SUCCESS"
        done_iso = datetime.now(timezone.utc).isoformat()

        # Pha 3: Cập nhật kết quả cuối cùng vào pending_actions
        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                UPDATE pending_actions
                SET status = ?,
                    edited_args = ?,
                    preview = ?,
                    result = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    new_status,
                    json.dumps(edited_args, ensure_ascii=False) if edited_args is not None else None,
                    json.dumps(updated_preview, ensure_ascii=False),
                    json.dumps(exec_result, ensure_ascii=False),
                    done_iso,
                    action_id,
                ),
            )
            conn.commit()

        # Ghi log kiểm toán (không ghi nội dung thư body)
        record_audit_log(
            action_type="APPROVED",
            tool_name=tool_name,
            original_args=self._sanitize_audit_args(tool_name, data["original_args"]) or {},
            edited_args=self._sanitize_audit_args(tool_name, edited_args),
            result=exec_result,
            status=audit_status,
            action_id=action_id,
            user_id=data.get("user_id"),
            db_path=self.db_path,
        )

        return {
            "id": action_id,
            "user_id": data.get("user_id"),
            "status": new_status,
            "tool_name": tool_name,
            "executed_args": execution_args,
            "original_args": data["original_args"],
            "edited_args": edited_args,
            "preview": updated_preview,
            "result": exec_result,
            "updated_at": done_iso,
        }

    def reject_action(self, action_id: str, reason: Optional[str] = None, user_id: Optional[int] = None) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        with get_connection(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM pending_actions WHERE id = ?", (action_id,))
            row = cursor.fetchone()
            if not row:
                raise ActionNotFoundError(f"Không tìm thấy Pending Action với id: {action_id}")

            self._check_ownership(row, user_id, action_id)

            data = self._parse_row(row)

            if data["status"] != "PENDING":
                raise ActionAlreadyProcessedError(
                    f"Action '{action_id}' không ở trạng thái PENDING (hiện tại: {data['status']}).",
                    status=data["status"],
                )

            cursor.execute(
                "UPDATE pending_actions SET status = 'REJECTED', updated_at = ? WHERE id = ?",
                (now_iso, action_id),
            )
            conn.commit()

        record_audit_log(
            action_type="REJECTED",
            tool_name=data["tool_name"],
            original_args=self._sanitize_audit_args(data["tool_name"], data["original_args"]) or {},
            result={"reason": reason or "Người dùng hủy bỏ"},
            status="REJECTED",
            action_id=action_id,
            user_id=data.get("user_id"),
            db_path=self.db_path,
        )

        return {
            "id": action_id,
            "user_id": data.get("user_id"),
            "status": "REJECTED",
            "message": "Đã hủy bỏ hành động thành công.",
            "updated_at": now_iso,
        }

confirm_service = ConfirmService()
