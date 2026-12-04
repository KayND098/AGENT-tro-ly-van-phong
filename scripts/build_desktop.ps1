<#
.SYNOPSIS
    Đóng gói Trợ lý Văn phòng AI thành ứng dụng Desktop Windows (.exe) độc lập.
.USAGE
    powershell -ExecutionPolicy Bypass -File scripts/build_desktop.ps1
#>
param(
    [switch]$SkipFrontendBuild,
    [switch]$InstallDeps
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host "=== 1. Kiểm tra & build giao diện Frontend ===" -ForegroundColor Cyan
if (-not $SkipFrontendBuild) {
    & npm.cmd --prefix frontend run build
    if ($LASTEXITCODE -ne 0) { throw "Build frontend thất bại." }
}
if (-not (Test-Path "frontend\dist\index.html")) {
    throw "Không tìm thấy frontend\dist\index.html. Hãy chạy build frontend trước."
}

Write-Host "=== 2. Kiểm tra thư viện Desktop (pywebview, pyinstaller) ===" -ForegroundColor Cyan
if ($InstallDeps) {
    python -m pip install -r backend\requirements.txt -r backend\requirements-desktop.txt
    if ($LASTEXITCODE -ne 0) { throw "Cài đặt thư viện Python thất bại." }
}

$pyiCheck = python -m PyInstaller --version 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Chưa cài PyInstaller. Chạy lại với cờ -InstallDeps hoặc: python -m pip install -r backend\requirements-desktop.txt"
}

Write-Host "=== 3. Đóng gói ứng dụng bằng PyInstaller ===" -ForegroundColor Cyan
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --icon "assets\app_icon.ico" `
    --name "TroLyVanPhongAI" `
    --add-data "frontend\dist;frontend\dist" `
    --add-data "backend\data\docs;backend\data\docs" `
    --hidden-import "uvicorn.logging" `
    --hidden-import "uvicorn.loops" `
    --hidden-import "uvicorn.loops.auto" `
    --hidden-import "uvicorn.protocols" `
    --hidden-import "uvicorn.protocols.http" `
    --hidden-import "uvicorn.protocols.http.auto" `
    --hidden-import "uvicorn.protocols.websockets" `
    --hidden-import "uvicorn.protocols.websockets.auto" `
    --hidden-import "uvicorn.lifespan" `
    --hidden-import "uvicorn.lifespan.on" `
    --hidden-import "webview" `
    desktop_app.py

if ($LASTEXITCODE -ne 0) { throw "Đóng gói PyInstaller thất bại." }

Write-Host ""
Write-Host "✓ Đóng gói thành công!" -ForegroundColor Green
Write-Host "  Mở ứng dụng tại: dist\TroLyVanPhongAI\TroLyVanPhongAI.exe" -ForegroundColor Green
Write-Host "  (Dữ liệu SQLite & tài liệu của bạn tự lưu tại %LOCALAPPDATA%\TroLyVanPhongAI)" -ForegroundColor Gray
