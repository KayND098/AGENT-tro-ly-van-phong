"""
backend/tests/test_desktop_app.py
Kiểm thử launcher Desktop App (desktop_app.py) và cơ chế phục vụ frontend/dist trong FastAPI.
"""
import os
from pathlib import Path

import desktop_app
from backend.app.main import _resolve_frontend_dist


def test_1_seed_sample_docs_only_when_empty(tmp_path: Path):
    fake_root = tmp_path / "resources"
    bundled = fake_root / "backend" / "data" / "docs"
    bundled.mkdir(parents=True)
    (bundled / "sample.md").write_text("# Mẫu\nNội dung mẫu", encoding="utf-8")

    user_docs = tmp_path / "user_docs"
    desktop_app.seed_sample_docs(user_docs, fake_root)
    assert (user_docs / "sample.md").is_file()

    # Nếu đã có file, không ghi đè hoặc copy thêm
    (user_docs / "sample.md").write_text("Đã chỉnh sửa", encoding="utf-8")
    (bundled / "extra.md").write_text("File mới", encoding="utf-8")
    desktop_app.seed_sample_docs(user_docs, fake_root)
    assert (user_docs / "sample.md").read_text(encoding="utf-8") == "Đã chỉnh sửa"
    assert not (user_docs / "extra.md").exists()


def test_2_resolve_frontend_dist_respects_env(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("FRONTEND_DIST_DIR", raising=False)
    monkeypatch.delenv("SERVE_FRONTEND_DIST", raising=False)
    assert _resolve_frontend_dist() is None

    fake_dist = tmp_path / "dist"
    fake_dist.mkdir()
    (fake_dist / "index.html").write_text("<html><body>SPA</body></html>", encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(fake_dist))
    assert _resolve_frontend_dist() == fake_dist.resolve()


def test_3_configure_desktop_environment_sets_safe_defaults(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop_app, "get_resource_root", lambda: tmp_path / "no_env_root")
    for key in ("AUTH_MODE", "LLM_PROVIDER", "EMAIL_PROVIDER", "DATABASE_PATH", "DOCS_DIR", "SERVE_FRONTEND_DIST", "APP_BASE_URL"):
        monkeypatch.delenv(key, raising=False)

    desktop_app.configure_desktop_environment(port=19999)
    assert os.environ["AUTH_MODE"] == "demo"
    assert os.environ["APP_BASE_URL"] == "http://127.0.0.1:19999"
    assert os.environ["SERVE_FRONTEND_DIST"] == "1"
    assert str(tmp_path / "TroLyVanPhongAI" / "app.db") == os.environ["DATABASE_PATH"]
