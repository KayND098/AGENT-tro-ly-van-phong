"""
backend/app/providers/sheets_provider.py
GoogleSheetsProvider kết nối Google Sheets API v4 theo từng người dùng.
- Dùng token riêng của user_id trong bảng user_google_tokens (scope spreadsheets).
- Mọi thao tác ghi/xóa (update_cells, delete_rows) CHỈ chạy sau khi người dùng bấm Duyệt qua ConfirmService.
- Giới hạn an toàn tối đa 100 dòng mỗi lệnh cập nhật/xóa.
"""
import logging
from typing import Any, Dict, List, Optional

from .gmail_provider import sanitize_sensitive_data
from .google_credentials import build_google_service

logger = logging.getLogger(__name__)

MAX_SHEETS_MUTATION_ROWS = 100


def _quote_sheet(sheet_name: str) -> str:
    safe = (sheet_name or "").replace("'", "''")
    return f"'{safe}'"


class GoogleSheetsProvider:
    def __init__(
        self,
        spreadsheet_id: str,
        token_data: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        service: Optional[Any] = None,
    ):
        self.spreadsheet_id = (spreadsheet_id or "").strip()
        self.token_data = token_data
        self.user_id = user_id
        self.service = service

    def _get_service(self):
        if self.service is not None:
            return self.service
        self.service = build_google_service("sheets", "v4", self.token_data, user_id=self.user_id)
        return self.service

    def _find_sheet_id(self, service: Any, sheet_name: str) -> Optional[int]:
        meta = service.spreadsheets().get(
            spreadsheetId=self.spreadsheet_id,
            fields="sheets.properties(sheetId,title)",
        ).execute()
        for sh in (meta or {}).get("sheets", []):
            props = sh.get("properties") or {}
            if props.get("title") == sheet_name:
                return int(props["sheetId"])
        return None

    def _list_sheet_titles(self, service: Any) -> List[str]:
        meta = service.spreadsheets().get(
            spreadsheetId=self.spreadsheet_id,
            fields="sheets.properties(title)",
        ).execute()
        titles: List[str] = []
        for sh in (meta or {}).get("sheets", []):
            title = (sh.get("properties") or {}).get("title")
            if title:
                titles.append(str(title))
        return titles

    def read_range(self, sheet_name: str, range_name: str = "A1:E15") -> Dict[str, Any]:
        service = self._get_service()
        if not service:
            raise RuntimeError("Dịch vụ Google Sheets chưa sẵn sàng hoặc token đã hết hạn.")
        target_sheet = (sheet_name or "").strip()
        available_sheets: List[str] = []
        try:
            if not target_sheet:
                available_sheets = self._list_sheet_titles(service)
                if not available_sheets:
                    raise RuntimeError("Bảng tính không có tab (sheet) nào.")
                target_sheet = available_sheets[0]

            try:
                full_range = f"{_quote_sheet(target_sheet)}!{range_name}"
                res = service.spreadsheets().values().get(
                    spreadsheetId=self.spreadsheet_id,
                    range=full_range,
                ).execute()
            except Exception as first_exc:
                # Nếu tên tab không khớp (vd AI đoán 'Sheet1' nhưng tab thật là tên tiếng Việt),
                # tự động dò danh sách tab thật và đọc tab đầu tiên.
                available_sheets = self._list_sheet_titles(service)
                if available_sheets and target_sheet not in available_sheets:
                    target_sheet = available_sheets[0]
                    full_range = f"{_quote_sheet(target_sheet)}!{range_name}"
                    res = service.spreadsheets().values().get(
                        spreadsheetId=self.spreadsheet_id,
                        range=full_range,
                    ).execute()
                else:
                    raise first_exc

            out: Dict[str, Any] = {
                "provider": "google",
                "spreadsheet_id": self.spreadsheet_id,
                "sheet_name": target_sheet,
                "range": range_name,
                "values": (res or {}).get("values", []),
            }
            if available_sheets:
                out["available_sheets"] = available_sheets
            return out
        except Exception as exc:
            clean_err = sanitize_sensitive_data(str(exc))
            logger.warning("Lỗi khi đọc Google Sheets: %s", clean_err)
            raise RuntimeError(f"Lỗi khi đọc Google Sheets: {clean_err}") from None

    def dry_run_delete_rows(self, sheet_name: str, count: int) -> Dict[str, Any]:
        fetch_end = min(max(count, 1) + 5, MAX_SHEETS_MUTATION_ROWS + 5)
        read_data = self.read_range(sheet_name=sheet_name, range_name=f"A1:Z{fetch_end}")
        data = read_data.get("values", [])
        total_available = max(0, len(data) - 1)
        rows_to_delete = data[1 : 1 + count] if total_available > 0 and count > 0 else []
        affected_range = (
            "Không có dòng dữ liệu nào"
            if total_available == 0
            else f"Hàng 2 đến Hàng {min(1 + count, len(data))}"
        )
        return {
            "title": f"Xác nhận xóa {count} dòng trong Google Sheet '{sheet_name}'",
            "action_type": "delete_rows",
            "provider": "google",
            "spreadsheet_id": self.spreadsheet_id,
            "sheet_name": sheet_name,
            "target_count": count,
            "total_available_rows": total_available,
            "affected_range": affected_range,
            "sample_rows_preview": rows_to_delete[:4],
            "warning": f"Hành động này sẽ XÓA VĨNH VIỄN {count} dòng dữ liệu trên Google Sheets '{sheet_name}'. Không thể hoàn tác!",
        }

    def delete_rows(self, sheet_name: str, count: int) -> Dict[str, Any]:
        if count <= 0:
            return {"success": False, "error": "invalid_count", "message": "Số dòng cần xóa phải lớn hơn 0."}
        if count > MAX_SHEETS_MUTATION_ROWS:
            return {
                "success": False,
                "error": "too_many_rows",
                "message": f"Giới hạn an toàn: mỗi lần chỉ xóa tối đa {MAX_SHEETS_MUTATION_ROWS} dòng.",
            }

        service = self._get_service()
        if not service:
            raise RuntimeError("Dịch vụ Google Sheets chưa sẵn sàng hoặc token đã hết hạn.")

        try:
            sheet_id = self._find_sheet_id(service, sheet_name)
            if sheet_id is None:
                return {"success": False, "error": "sheet_not_found", "message": f"Không tìm thấy tab '{sheet_name}' trong Google Sheet."}

            body = {
                "requests": [
                    {
                        "deleteDimension": {
                            "range": {
                                "sheetId": sheet_id,
                                "dimension": "ROWS",
                                "startIndex": 1,
                                "endIndex": 1 + count,
                            }
                        }
                    }
                ]
            }
            service.spreadsheets().batchUpdate(spreadsheetId=self.spreadsheet_id, body=body).execute()
            return {
                "success": True,
                "provider": "google",
                "spreadsheet_id": self.spreadsheet_id,
                "sheet_name": sheet_name,
                "deleted_count": count,
            }
        except Exception as exc:
            clean_err = sanitize_sensitive_data(str(exc))
            logger.warning("Lỗi khi xóa dòng Google Sheets: %s", clean_err)
            raise RuntimeError(f"Lỗi khi xóa dòng trên Google Sheets: {clean_err}") from None

    def update_cells(self, sheet_name: str, range_name: str, values: List[List[Any]]) -> Dict[str, Any]:
        if len(values) > MAX_SHEETS_MUTATION_ROWS:
            return {
                "success": False,
                "error": "too_many_rows",
                "message": f"Giới hạn an toàn: mỗi lần chỉ cập nhật tối đa {MAX_SHEETS_MUTATION_ROWS} dòng.",
            }

        service = self._get_service()
        if not service:
            raise RuntimeError("Dịch vụ Google Sheets chưa sẵn sàng hoặc token đã hết hạn.")

        try:
            full_range = f"{_quote_sheet(sheet_name)}!{range_name}"
            res = service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range=full_range,
                valueInputOption="USER_ENTERED",
                body={"values": values},
            ).execute()
            return {
                "success": True,
                "provider": "google",
                "spreadsheet_id": self.spreadsheet_id,
                "sheet_name": sheet_name,
                "range": range_name,
                "updated_rows": int((res or {}).get("updatedRows", len(values))),
                "updated_cells": int((res or {}).get("updatedCells", 0)),
            }
        except Exception as exc:
            clean_err = sanitize_sensitive_data(str(exc))
            logger.warning("Lỗi khi cập nhật ô Google Sheets: %s", clean_err)
            raise RuntimeError(f"Lỗi khi cập nhật Google Sheets: {clean_err}") from None
