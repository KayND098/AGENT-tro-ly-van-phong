"""
desktop_app.py
Khởi chạy Trợ lý Văn phòng AI như một ứng dụng Desktop Windows độc lập:
- Tự khởi động backend FastAPI trên cổng nội bộ rảnh (127.0.0.1:<port>)
- Tự phục vụ giao diện React đã build (frontend/dist)
- Mở cửa sổ native bằng pywebview (Edge WebView2 trên Windows 10/11);
  nếu máy chưa cài pywebview thì tự fallback mở cửa sổ ứng dụng Edge/Chrome (--app=...)
- Khi đóng cửa sổ, tự động tắt backend sạch sẽ.

Chạy trực tiếp bằng Python:
    python desktop_app.py

Hoặc đóng gói thành .exe bằng:
    powershell -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
"""
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

APP_VERSION = "1.6.4"
APP_TITLE = f"Trợ lý Văn phòng AI v{APP_VERSION}"
DEFAULT_PORT = 18765


def get_resource_root() -> Path:
    """Trả về thư mục chứa tài nguyên (hỗ trợ cả chạy Python thường và PyInstaller .exe)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent


def get_user_data_dir() -> Path:
    """Thư mục lưu dữ liệu bền vững cho người dùng trên Windows (%LOCALAPPDATA%\\TroLyVanPhongAI)."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data) / "TroLyVanPhongAI"
    else:
        base = Path.home() / ".tro_ly_van_phong_ai"
    base.mkdir(parents=True, exist_ok=True)
    return base


def seed_sample_docs(target_docs_dir: Path, resource_root: Path) -> None:
    """Sao chép bộ tài liệu nội bộ mẫu vào thư mục dữ liệu người dùng ở lần chạy đầu tiên."""
    target_docs_dir.mkdir(parents=True, exist_ok=True)
    if any(target_docs_dir.iterdir()):
        return
    bundled_docs = resource_root / "backend" / "data" / "docs"
    if not bundled_docs.is_dir():
        return
    for item in bundled_docs.iterdir():
        if item.is_file():
            shutil.copy2(item, target_docs_dir / item.name)


def pick_free_port(preferred: int = DEFAULT_PORT) -> int:
    """Ưu tiên cổng mặc định; nếu đang bận thì xin OS cấp một cổng 127.0.0.1 rảnh."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return int(s.getsockname()[1])
            except OSError:
                continue
    return preferred


def configure_desktop_environment(port: int) -> Path:
    """Thiết lập biến môi trường mặc định an toàn cho chế độ Desktop App."""
    resource_root = get_resource_root()
    data_dir = get_user_data_dir()
    docs_dir = data_dir / "docs"
    seed_sample_docs(docs_dir, resource_root)

    # Nạp file .env cạnh .exe hoặc ở thư mục dự án bằng thuần Python (không phụ thuộc python-dotenv khi đóng gói .exe)
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else resource_root
    env_file = exe_dir / ".env"
    if env_file.is_file():
        try:
            for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip()
                if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
                    v = v[1:-1]
                if k:
                    os.environ.setdefault(k, v)
        except Exception:
            pass

    # Đảm bảo đường dẫn tương đối GOOGLE_WEB_CLIENT_FILE luôn phân giải theo thư mục chứa .exe
    raw_client_file = (os.environ.get("GOOGLE_WEB_CLIENT_FILE") or "").strip()
    if raw_client_file and not Path(raw_client_file).is_absolute():
        candidate_secret = (exe_dir / raw_client_file).resolve()
        if candidate_secret.is_file():
            os.environ["GOOGLE_WEB_CLIENT_FILE"] = str(candidate_secret)

    os.environ.setdefault("AUTH_MODE", "demo")
    os.environ.setdefault("LLM_PROVIDER", "fake")
    os.environ.setdefault("EMAIL_PROVIDER", "mock")
    os.environ.setdefault("CALENDAR_PROVIDER", "mock")
    os.environ.setdefault("SHEETS_PROVIDER", "mock")

    # Tránh dùng nhầm đường dẫn Linux của Docker (/data/..., /app/...) khi chạy Desktop Windows
    cur_db = (os.environ.get("DATABASE_PATH") or "").strip()
    if not cur_db or cur_db.startswith("/data/") or cur_db.startswith("/app/"):
        os.environ["DATABASE_PATH"] = str(data_dir / "app.db")

    cur_docs = (os.environ.get("DOCS_DIR") or "").strip()
    if not cur_docs or cur_docs.startswith("/data/") or cur_docs.startswith("/app/"):
        os.environ["DOCS_DIR"] = str(docs_dir)

    # Nếu AUTH_MODE=google và người dùng đã cấu hình APP_BASE_URL cục bộ (vd http://localhost:5173)
    # để khớp Authorized Redirect URI trên Google Cloud Console thì giữ nguyên URL đó.
    auth_mode = (os.environ.get("AUTH_MODE") or "demo").strip().lower()
    existing_base = (os.environ.get("APP_BASE_URL") or "").strip().rstrip("/")
    if auth_mode == "google" and existing_base.startswith(("http://localhost:", "http://127.0.0.1:")):
        os.environ["APP_BASE_URL"] = existing_base
    else:
        os.environ["APP_BASE_URL"] = f"http://127.0.0.1:{port}"

    os.environ["SERVE_FRONTEND_DIST"] = "1"

    dist_dir = resource_root / "frontend" / "dist"
    if (dist_dir / "index.html").is_file():
        os.environ["FRONTEND_DIST_DIR"] = str(dist_dir)

    return resource_root


def wait_for_health(url: str, timeout_seconds: float = 20.0) -> bool:
    """Đợi backend khởi động xong và trả 200 OK tại /health."""
    deadline = time.monotonic() + timeout_seconds
    health_url = f"{url.rstrip('/')}/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def _launch_browser_app_fallback(url: str) -> None:
    """Fallback khi chưa cài pywebview: mở Edge/Chrome ở chế độ cửa sổ app (--app=)."""
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for browser_exe in candidates:
        if browser_exe.is_file():
            proc = subprocess.Popen([str(browser_exe), f"--app={url}", "--window-size=1280,820"])
            proc.wait()
            return
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass


def main() -> None:
    # Khi chạy ở chế độ --windowed (.exe) hoặc pythonw.exe, sys.stdout/sys.stderr có thể là None
    # -> gây lỗi "'NoneType' object has no attribute 'isatty'" trong uvicorn.logging.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    port = pick_free_port(DEFAULT_PORT)
    configure_desktop_environment(port)
    base_url = os.environ["APP_BASE_URL"].rstrip("/")
    parsed = urllib.parse.urlparse(base_url)
    bind_port = parsed.port or port
    bind_host = "127.0.0.1"

    # Đảm bảo import được backend.app.main
    root_str = str(get_resource_root())
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    import uvicorn
    from backend.app.main import app as fastapi_app

    config = uvicorn.Config(
        app=fastapi_app,
        host=bind_host,
        port=bind_port,
        log_level="warning",
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    if not wait_for_health(base_url, timeout_seconds=20.0):
        logging.error("Backend không khởi động kịp trong 20 giây.")
        server.should_exit = True
        sys.exit(1)

    try:
        import webview  # type: ignore

        # Lưu hồ sơ WebView2 (cookie phiên đăng nhập & localStorage) bền vững tại %LOCALAPPDATA%\TroLyVanPhongAI\webview_profile
        # để không phải đăng nhập Google hay kết nối lại Gmail mỗi lần mở app (duy trì theo SESSION_DAYS).
        webview_profile = get_user_data_dir() / "webview_profile"
        webview_profile.mkdir(parents=True, exist_ok=True)

        webview.create_window(
            title=APP_TITLE,
            url=base_url,
            width=1280,
            height=820,
            min_size=(960, 640),
        )
        webview.start(
            gui="edgechromium",
            private_mode=False,
            storage_path=str(webview_profile),
        )
    except ImportError:
        logging.warning("Chưa cài pywebview; mở tạm bằng cửa sổ Edge/Chrome --app.")
        _launch_browser_app_fallback(base_url)
    finally:
        server.should_exit = True
        server_thread.join(timeout=3.0)


if __name__ == "__main__":
    main()
