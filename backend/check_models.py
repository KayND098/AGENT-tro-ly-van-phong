import os
import time
from pathlib import Path
from dotenv import load_dotenv

_backend_dir = Path(__file__).resolve().parent
if (_backend_dir / ".env").exists():
    load_dotenv(_backend_dir / ".env")
elif (_backend_dir.parent / ".env").exists():
    load_dotenv(_backend_dir.parent / ".env")

from google import genai

api_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not api_key:
    print("THIEU GEMINI_API_KEY trong .env — khong the kiem tra mo hinh.")
    raise SystemExit(1)

primary_model = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
fallback_model = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash").strip()

configured = [("GEMINI_MODEL", primary_model)]
if fallback_model:
    configured.append(("GEMINI_FALLBACK_MODEL", fallback_model))

extra_candidates = [
    "gemini-3.8-flash",
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]

client = genai.Client(api_key=api_key)

print("=== KIEM TRA CAU HINH TRONG .ENV ===")
for label, name in configured:
    ok = False
    for attempt in range(2):
        try:
            r = client.models.generate_content(model=name, contents="Chào bạn, trả lời đúng 5 từ.")
            print(f"[SAN SANG] {label}={name} -> {(r.text or '').strip()[:60]}")
            ok = True
            break
        except Exception as e:
            msg = f"{type(e).__name__} {str(e)[:90]}"
            if api_key in msg:
                msg = msg.replace(api_key, "[REDACTED]")
            if ("503" in msg or "429" in msg) and attempt == 0:
                time.sleep(2)
                continue
            print(f"[LOI]      {label}={name} -> {msg}")
            break

print("\n=== DANH SACH MO HINH THAM KHAO ===")
seen = {m for _, m in configured}
for name in extra_candidates:
    if name in seen:
        continue
    try:
        r = client.models.generate_content(model=name, contents="Chào bạn, trả lời đúng 5 từ.")
        print(f"[SAN SANG] {name} -> {(r.text or '').strip()[:60]}")
    except Exception as e:
        msg = f"{type(e).__name__} {str(e)[:90]}"
        if api_key in msg:
            msg = msg.replace(api_key, "[REDACTED]")
        print(f"[LOI]      {name} -> {msg}")
