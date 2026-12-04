"""
backend/tests/test_drive_search.py
Kiểm thử tool search_drive_files (mock và GoogleDriveProvider).
"""
from unittest.mock import MagicMock

from backend.app.tools.drive import search_drive_files_handler
from backend.app.tools.registry import RiskLevel, registry


def test_1_search_drive_files_registered_as_read():
    tool = registry.get("search_drive_files")
    assert tool is not None
    assert tool.risk_level == RiskLevel.READ


def test_2_mock_drive_search_finds_shared_sheet(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "demo")
    res = search_drive_files_handler(query="Khách hàng", shared_with_me=True)
    assert res["provider"] == "mock"
    assert res["count"] == 1
    assert res["files"][0]["id"] == "mock-sheet-khach-hang-001"


def test_3_google_drive_returns_not_connected_when_missing_scope(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "google")
    monkeypatch.setenv("DRIVE_PROVIDER", "google")
    monkeypatch.setattr("backend.app.tools.drive.get_user_google_token", lambda uid: {"scopes": "openid email"})
    res = search_drive_files_handler(query="tân nguyệt", user={"id": 1, "email": "u@example.com"})
    assert res["error"] == "drive_not_connected"


def test_4_google_drive_search_executes_with_scope(monkeypatch):
    from backend.app.auth.config import DRIVE_READONLY_SCOPE

    monkeypatch.setenv("AUTH_MODE", "google")
    monkeypatch.setenv("DRIVE_PROVIDER", "google")
    monkeypatch.setattr(
        "backend.app.tools.drive.get_user_google_token",
        lambda uid: {"scopes": f"openid {DRIVE_READONLY_SCOPE}"},
    )
    fake_service = MagicMock()
    fake_service.files.return_value.list.return_value.execute.return_value = {
        "files": [
            {
                "id": "sheet-tan-nguyet-123",
                "name": "Sheet Tân Nguyệt",
                "mimeType": "application/vnd.google-apps.spreadsheet",
                "webViewLink": "https://docs.google.com/spreadsheets/d/sheet-tan-nguyet-123/edit",
                "modifiedTime": "2026-12-04T08:00:00Z",
                "shared": True,
                "owners": [{"displayName": "Minh"}],
            }
        ]
    }
    monkeypatch.setattr("backend.app.providers.drive_provider.build_google_service", lambda **kw: fake_service)

    res = search_drive_files_handler(
        query="tân nguyệt",
        file_type="sheet",
        shared_with_me=True,
        user={"id": 1, "email": "u@example.com"},
    )
    assert res["provider"] == "google"
    assert res["count"] == 1
    assert res["files"][0]["id"] == "sheet-tan-nguyet-123"


def test_5_read_drive_file_reads_google_doc_and_sheet(monkeypatch):
    from backend.app.auth.config import DRIVE_READONLY_SCOPE
    from backend.app.tools.drive import read_drive_file_handler

    monkeypatch.setenv("AUTH_MODE", "google")
    monkeypatch.setenv("DRIVE_PROVIDER", "google")
    monkeypatch.setattr(
        "backend.app.tools.drive.get_user_google_token",
        lambda uid: {"scopes": f"openid {DRIVE_READONLY_SCOPE}"},
    )
    fake_service = MagicMock()
    fake_service.files.return_value.get.return_value.execute.return_value = {
        "id": "doc-123",
        "name": "Biên bản họp",
        "mimeType": "application/vnd.google-apps.document",
        "webViewLink": "https://docs.google.com/document/d/doc-123/edit",
        "modifiedTime": "2026-12-04T09:00:00Z",
    }
    fake_service.files.return_value.export.return_value.execute.return_value = (
        "Nội dung biên bản họp tuần 1 tháng 12.".encode("utf-8")
    )
    monkeypatch.setattr("backend.app.providers.drive_provider.build_google_service", lambda **kw: fake_service)

    res = read_drive_file_handler(file_id="doc-123", user={"id": 1, "email": "u@example.com"})
    assert res["provider"] == "google"
    assert res["name"] == "Biên bản họp"
    assert "biên bản họp" in res["content"].lower()
