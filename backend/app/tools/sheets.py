import logging
import os
from typing import Any, Dict, List, Optional

from .registry import RiskLevel, registry

logger = logging.getLogger(__name__)


class MockSheetsProvider:
    def __init__(self):
        # Giả lập các sheet mẫu dùng cho demo & kiểm thử
        self.sheets: Dict[str, List[List[Any]]] = {
            "Doanh thu": [
                ["Mã ĐH", "Khách hàng", "Doanh thu (VNĐ)", "Trạng thái", "Ngày tạo"],
                ["DH001", "Công ty Alpha", 15000000, "Đã thanh toán", "2026-10-01"],
                ["DH002", "Công ty Beta", 8500000, "Chờ duyệt", "2026-10-02"],
                ["DH003", "Anh Tuấn", 3200000, "Đã thanh toán", "2026-10-03"],
                ["DH004", "Chị Mai", 12000000, "Đã hủy", "2026-10-04"],
                ["DH005", "Tập đoàn Gamma", 45000000, "Đã thanh toán", "2026-10-05"],
                ["DH006", "Cửa hàng X", 6700000, "Đã thanh toán", "2026-10-06"],
                ["DH007", "Công ty Delta", 19500000, "Chờ duyệt", "2026-10-07"],
                ["DH008", "Đại lý Y", 24000000, "Đã thanh toán", "2026-10-08"],
                ["DH009", "Anh Hùng", 5100000, "Đã thanh toán", "2026-10-09"],
                ["DH010", "Chị Lan", 17800000, "Đã thanh toán", "2026-10-10"],
                ["DH011", "Công ty Omega", 31000000, "Đang xử lý", "2026-10-11"],
                ["DH012", "Cửa hàng Z", 4200000, "Đã thanh toán", "2026-10-12"],
            ],
            "Khách hàng": [
                ["Mã KH", "Tên khách hàng", "Email", "Phân loại", "Trạng thái"],
                ["KH001", "Công ty Alpha", "contact@alpha.vn", "VIP", "Đang hợp tác"],
                ["KH002", "Công ty Beta", "info@beta.vn", "Tiềm năng", "Đang chăm sóc"],
                ["KH003", "Tập đoàn Gamma", "sales@gamma.vn", "VIP", "Đang hợp tác"],
                ["KH004", "Công ty Delta", "hello@delta.vn", "Thường", "Tạm ngưng"],
                ["KH005", "Đại lý Phương Nam", "nam@phuongnam.vn", "VIP", "Đang hợp tác"],
            ],
        }

    def read_range(self, sheet_name: str, range_name: str = "A1:E15") -> Dict[str, Any]:
        data = self.sheets.get(sheet_name, [])
        return {"sheet_name": sheet_name, "range": range_name, "values": data, "provider": "mock"}

    def dry_run_update_cells(self, sheet_name: str, range_name: str, values: List[List[Any]]) -> Dict[str, Any]:
        return {
            "title": f"Xác nhận cập nhật ô '{range_name}' trong Sheet '{sheet_name}'",
            "action_type": "update_cells",
            "provider": "mock",
            "sheet_name": sheet_name,
            "range_name": range_name,
            "values": values,
            "updated_rows": len(values),
            "warning": f"Hành động này sẽ ghi đè dữ liệu tại vùng '{range_name}' của sheet '{sheet_name}'.",
        }

    def update_cells(self, sheet_name: str, range_name: str, values: List[List[Any]]) -> Dict[str, Any]:
        if sheet_name not in self.sheets:
            self.sheets[sheet_name] = []
        if values:
            self.sheets[sheet_name] = self.sheets[sheet_name][:1] + list(values) + self.sheets[sheet_name][1 + len(values):]
        return {
            "success": True,
            "provider": "mock",
            "sheet_name": sheet_name,
            "range": range_name,
            "updated_rows": len(values),
            "values": values,
        }

    def dry_run_delete_rows(self, sheet_name: str, count: int) -> Dict[str, Any]:
        data = self.sheets.get(sheet_name, [])
        total_available = max(0, len(data) - 1)
        rows_to_delete = data[1 : 1 + count] if total_available > 0 and count > 0 else []
        if total_available == 0:
            affected_range = "Không có dòng dữ liệu nào"
        else:
            end_row = min(1 + count, len(data))
            affected_range = f"Hàng 2 đến Hàng {end_row}"
        return {
            "title": f"Xác nhận xóa {count} dòng trong Sheet '{sheet_name}'",
            "action_type": "delete_rows",
            "provider": "mock",
            "sheet_name": sheet_name,
            "target_count": count,
            "total_available_rows": total_available,
            "affected_range": affected_range,
            "sample_rows_preview": rows_to_delete[:4],
            "warning": f"Hành động này sẽ XÓA VĨNH VIỄN {count} dòng dữ liệu trong sheet '{sheet_name}'. Không thể tự động khôi phục!",
        }

    def delete_rows(self, sheet_name: str, count: int) -> Dict[str, Any]:
        if count <= 0:
            return {"success": False, "error": "invalid_count", "message": "Số dòng cần xóa phải lớn hơn 0."}
        if sheet_name not in self.sheets:
            return {"success": False, "error": "sheet_not_found", "message": f"Không tìm thấy sheet '{sheet_name}'"}

        current = self.sheets[sheet_name]
        header = current[:1]
        remaining = current[1 + count :]
        self.sheets[sheet_name] = header + remaining
        return {
            "success": True,
            "provider": "mock",
            "sheet_name": sheet_name,
            "deleted_count": count,
            "remaining_rows": max(0, len(self.sheets[sheet_name]) - 1),
        }


sheets_provider = MockSheetsProvider()


def _is_demo_mode() -> bool:
    try:
        from ..auth.config import is_demo_mode
        return is_demo_mode()
    except Exception:
        return os.getenv("AUTH_MODE", "google").strip().lower() == "demo"


def _use_google_sheets() -> bool:
    if _is_demo_mode():
        return False
    return os.getenv("SHEETS_PROVIDER", "mock").strip().lower() == "google"


def _resolve_spreadsheet_id(spreadsheet_id: Optional[str]) -> str:
    return (spreadsheet_id or os.getenv("GOOGLE_SHEETS_DEFAULT_ID", "")).strip()


def _get_user_sheets_token(user: Optional[Dict[str, Any]]) -> tuple[Optional[Dict[str, Any]], Optional[int], Optional[str]]:
    user_id = user.get("id") if isinstance(user, dict) else None
    if user_id is None:
        return None, None, "Tài khoản chưa kết nối Google Sheets. Vui lòng vào Cài đặt để kết nối."

    try:
        from ..auth.config import SHEETS_SCOPE
        from ..auth.db_auth import get_user_google_token
        token_data = get_user_google_token(user_id)
    except Exception as exc:
        logger.warning("Không thể đọc token Google Sheets từ DB: %s", type(exc).__name__)
        return None, user_id, "Không thể kiểm tra kết nối Google Sheets lúc này."

    if not token_data or not token_data.get("access_token"):
        return None, user_id, "Tài khoản của bạn chưa kết nối Google Sheets. Vui lòng vào Cài đặt -> Google Workspace để kết nối."

    granted_scopes = set((token_data.get("scopes") or "").split())
    if SHEETS_SCOPE not in granted_scopes:
        return None, user_id, "Bạn chưa cấp quyền Google Sheets. Vui lòng vào Cài đặt và bấm 'Kết nối Google Sheets'."

    return token_data, user_id, None


def read_range_handler(
    sheet_name: str,
    range_name: str = "A1:E15",
    spreadsheet_id: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not _use_google_sheets():
        return sheets_provider.read_range(sheet_name=sheet_name, range_name=range_name)

    token_data, user_id, err_msg = _get_user_sheets_token(user)
    if err_msg:
        return {"sheet_name": sheet_name, "range": range_name, "values": [], "error": "sheets_not_connected", "message": err_msg}

    sid = _resolve_spreadsheet_id(spreadsheet_id)
    if not sid:
        return {
            "sheet_name": sheet_name,
            "range": range_name,
            "values": [],
            "error": "spreadsheet_id_missing",
            "message": "Chưa cấu hình GOOGLE_SHEETS_DEFAULT_ID và không có spreadsheet_id trong yêu cầu.",
        }

    from ..providers.gmail_provider import sanitize_sensitive_data
    from ..providers.sheets_provider import GoogleSheetsProvider

    provider = GoogleSheetsProvider(spreadsheet_id=sid, token_data=token_data, user_id=user_id)
    try:
        return provider.read_range(sheet_name=sheet_name, range_name=range_name)
    except Exception as exc:
        logger.warning("Lỗi đọc Google Sheets: %s", sanitize_sensitive_data(str(exc)))
        return {
            "sheet_name": sheet_name,
            "range": range_name,
            "values": [],
            "error": "sheets_read_failed",
            "message": "Không thể đọc Google Sheets lúc này. Vui lòng kiểm tra quyền truy cập và spreadsheet_id.",
        }


def update_cells_handler(
    sheet_name: str,
    range_name: str,
    values: List[List[Any]],
    spreadsheet_id: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not _use_google_sheets():
        return sheets_provider.update_cells(sheet_name=sheet_name, range_name=range_name, values=values)

    token_data, user_id, err_msg = _get_user_sheets_token(user)
    if err_msg:
        return {"success": False, "error": "sheets_not_connected", "message": err_msg}

    sid = _resolve_spreadsheet_id(spreadsheet_id)
    if not sid:
        return {
            "success": False,
            "error": "spreadsheet_id_missing",
            "message": "Chưa cấu hình GOOGLE_SHEETS_DEFAULT_ID hoặc thiếu spreadsheet_id.",
        }

    from ..providers.gmail_provider import sanitize_sensitive_data
    from ..providers.sheets_provider import GoogleSheetsProvider

    provider = GoogleSheetsProvider(spreadsheet_id=sid, token_data=token_data, user_id=user_id)
    try:
        return provider.update_cells(sheet_name=sheet_name, range_name=range_name, values=values)
    except Exception as exc:
        logger.warning("Lỗi cập nhật Google Sheets: %s", sanitize_sensitive_data(str(exc)))
        return {
            "success": False,
            "error": "sheets_update_failed",
            "message": "Không thể cập nhật Google Sheets lúc này. Vui lòng kiểm tra kết nối.",
        }


def update_cells_preview(
    sheet_name: str,
    range_name: str,
    values: List[List[Any]],
    spreadsheet_id: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    preview = sheets_provider.dry_run_update_cells(sheet_name=sheet_name, range_name=range_name, values=values)
    if _use_google_sheets():
        preview["provider"] = "google"
        preview["spreadsheet_id"] = _resolve_spreadsheet_id(spreadsheet_id)
        preview["warning"] = f"Hành động này sẽ ghi đè dữ liệu thật tại vùng '{range_name}' của Google Sheet '{sheet_name}'."
    return preview


def delete_rows_handler(
    sheet_name: str,
    count: int,
    spreadsheet_id: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not _use_google_sheets():
        return sheets_provider.delete_rows(sheet_name=sheet_name, count=count)

    token_data, user_id, err_msg = _get_user_sheets_token(user)
    if err_msg:
        return {"success": False, "error": "sheets_not_connected", "message": err_msg}

    sid = _resolve_spreadsheet_id(spreadsheet_id)
    if not sid:
        return {
            "success": False,
            "error": "spreadsheet_id_missing",
            "message": "Chưa cấu hình GOOGLE_SHEETS_DEFAULT_ID hoặc thiếu spreadsheet_id.",
        }

    from ..providers.gmail_provider import sanitize_sensitive_data
    from ..providers.sheets_provider import GoogleSheetsProvider

    provider = GoogleSheetsProvider(spreadsheet_id=sid, token_data=token_data, user_id=user_id)
    try:
        return provider.delete_rows(sheet_name=sheet_name, count=count)
    except Exception as exc:
        logger.warning("Lỗi xóa dòng Google Sheets: %s", sanitize_sensitive_data(str(exc)))
        return {
            "success": False,
            "error": "sheets_delete_failed",
            "message": "Không thể xóa dòng trên Google Sheets lúc này. Vui lòng kiểm tra kết nối.",
        }


def delete_rows_preview(
    sheet_name: str,
    count: int,
    spreadsheet_id: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not _use_google_sheets():
        return sheets_provider.dry_run_delete_rows(sheet_name=sheet_name, count=count)

    token_data, user_id, err_msg = _get_user_sheets_token(user)
    sid = _resolve_spreadsheet_id(spreadsheet_id)
    if not err_msg and sid:
        try:
            from ..providers.sheets_provider import GoogleSheetsProvider
            provider = GoogleSheetsProvider(spreadsheet_id=sid, token_data=token_data, user_id=user_id)
            return provider.dry_run_delete_rows(sheet_name=sheet_name, count=count)
        except Exception as exc:
            logger.warning("Không thể lấy dry-run preview trực tiếp từ Google Sheets: %s", type(exc).__name__)

    return {
        "title": f"Xác nhận xóa {count} dòng trong Google Sheet '{sheet_name}'",
        "action_type": "delete_rows",
        "provider": "google",
        "spreadsheet_id": sid,
        "sheet_name": sheet_name,
        "target_count": count,
        "total_available_rows": 0,
        "affected_range": f"Hàng 2 đến Hàng {1 + max(0, count)}",
        "sample_rows_preview": [],
        "warning": err_msg or "Chưa cấu hình GOOGLE_SHEETS_DEFAULT_ID hoặc chưa kết nối Google Sheets.",
    }


registry.register(
    name="read_range",
    description="Đọc dữ liệu từ bảng tính Google Sheets.",
    risk_level=RiskLevel.READ,
    parameters={
        "type": "object",
        "properties": {
            "sheet_name": {"type": "string", "description": "Tên tab sheet"},
            "range_name": {"type": "string", "description": "Dải ô cần đọc, ví dụ: A1:D10"},
            "spreadsheet_id": {"type": "string", "description": "ID Google Spreadsheet (tùy chọn nếu đã đặt mặc định)"},
        },
        "required": ["sheet_name"],
    },
    execute_fn=read_range_handler,
)

registry.register(
    name="update_cells",
    description="Cập nhật ô trong Google Sheets (yêu cầu xác nhận).",
    risk_level=RiskLevel.CONFIRM,
    parameters={
        "type": "object",
        "properties": {
            "sheet_name": {"type": "string", "description": "Tên tab sheet"},
            "range_name": {"type": "string", "description": "Dải ô cần cập nhật, ví dụ: A2:C3"},
            "values": {"type": "array", "description": "Mảng 2 chiều các giá trị hàng/cột mới"},
            "spreadsheet_id": {"type": "string", "description": "ID Google Spreadsheet (tùy chọn)"},
        },
        "required": ["sheet_name", "range_name", "values"],
    },
    execute_fn=update_cells_handler,
    dry_run_fn=update_cells_preview,
)

registry.register(
    name="delete_rows",
    description="Xóa các hàng đầu tiên trong bảng tính (yêu cầu xác nhận và dry-run).",
    risk_level=RiskLevel.CONFIRM,
    parameters={
        "type": "object",
        "properties": {
            "sheet_name": {"type": "string", "description": "Tên tab sheet"},
            "count": {"type": "integer", "description": "Số dòng cần xóa"},
            "spreadsheet_id": {"type": "string", "description": "ID Google Spreadsheet (tùy chọn)"},
        },
        "required": ["sheet_name", "count"],
    },
    execute_fn=delete_rows_handler,
    dry_run_fn=delete_rows_preview,
)
