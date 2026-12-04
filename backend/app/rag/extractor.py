"""
backend/app/rag/extractor.py
Trích xuất văn bản an toàn từ các định dạng tài liệu nội bộ: .md, .txt, .pdf, .docx.
- Kiểm định phần mở rộng, kích thước tệp (<= 10 MB), magic bytes và chống zip-bomb.
- Ưu tiên dùng thư viện pypdf / python-docx nếu đã cài; tự động fallback sang parser thuần Python (stdlib)
  cho cả .docx (zipfile + XML) và .pdf (FlateDecode + BT/ET text operators) để hoạt động không phụ thuộc mạng.
"""
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Tuple

SUPPORTED_EXTENSIONS = frozenset({".md", ".txt", ".pdf", ".docx"})
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_DOCX_XML_BYTES = 25 * 1024 * 1024   # Chống zip-bomb khi giải nén XML trong .docx


class DocumentValidationError(ValueError):
    """Lỗi dữ liệu đầu vào không hợp lệ (định dạng, tên tệp, nội dung hỏng)."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def sanitize_filename(raw_name: str) -> str:
    """
    Chuẩn hóa tên file an toàn, ngăn chặn Path Traversal và ký tự điều khiển.
    Giữ lại chữ cái tiếng Việt/Unicode, chữ số, dấu gạch ngang/dưới/chấm/khoảng trắng.
    """
    if not raw_name or not isinstance(raw_name, str):
        raise DocumentValidationError("Tên tệp không được để trống.")

    if ".." in raw_name or "/" in raw_name or "\\" in raw_name or ":" in raw_name or "\x00" in raw_name:
        raise DocumentValidationError("Tên tệp chứa ký tự đường dẫn không hợp lệ.")

    name = unicodedata.normalize("NFC", raw_name.strip())
    # Loại bỏ ký tự điều khiển hoặc ký tự nguy hiểm trên hệ điều hành
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ")
    if not name:
        raise DocumentValidationError("Tên tệp không hợp lệ.")

    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise DocumentValidationError(f"Định dạng '{ext or '(không có)'}' không được hỗ trợ. Chỉ chấp nhận: {allowed}.")

    stem = Path(name).stem.strip()
    if not stem:
        raise DocumentValidationError("Tên tệp không hợp lệ.")

    if len(name) > 160:
        stem = stem[: 150 - len(ext)].rstrip()
        name = f"{stem}{ext}"

    return name


def validate_file_bytes(filename: str, data: bytes) -> Tuple[str, str]:
    """
    Kiểm định toàn diện tên file, dung lượng và magic bytes.
    Trả về (clean_filename, extension).
    """
    clean_name = sanitize_filename(filename)
    ext = Path(clean_name).suffix.lower()

    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise DocumentValidationError("Tệp tải lên rỗng.")

    if len(data) > MAX_FILE_SIZE_BYTES:
        raise DocumentValidationError(
            f"Tệp vượt quá dung lượng tối đa cho phép ({MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB).",
            status_code=413,
        )

    if ext in (".md", ".txt"):
        if b"\x00" in data:
            raise DocumentValidationError("Tệp văn bản không hợp lệ (chứa dữ liệu nhị phân).")
    elif ext == ".pdf":
        if not bytes(data).lstrip().startswith(b"%PDF-"):
            raise DocumentValidationError("Tệp không đúng định dạng PDF hợp lệ (sai chữ ký %PDF-).")
    elif ext == ".docx":
        if not bytes(data).startswith(b"PK"):
            raise DocumentValidationError("Tệp không đúng định dạng DOCX hợp lệ.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise DocumentValidationError("Tệp DOCX thiếu nội dung tài liệu (word/document.xml).")
                info = zf.getinfo("word/document.xml")
                if info.file_size > MAX_DOCX_XML_BYTES:
                    raise DocumentValidationError("Tệp DOCX có kích thước giải nén vượt giới hạn an toàn.", status_code=413)
        except DocumentValidationError:
            raise
        except Exception:
            raise DocumentValidationError("Tệp DOCX bị hỏng hoặc không thể mở.")

    return clean_name, ext


def _extract_docx_stdlib(data: bytes) -> str:
    """Trích xuất văn bản từ DOCX bằng zipfile + XML chuẩn (giữ heading và bảng)."""
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        info = zf.getinfo("word/document.xml")
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise DocumentValidationError("Tệp DOCX vượt giới hạn kích thước giải nén an toàn.", status_code=413)
        xml_bytes = zf.read("word/document.xml")

    root = ET.fromstring(xml_bytes)
    body = root.find(f"{w_ns}body")
    if body is None:
        return ""

    lines = []
    for child in body:
        if child.tag == f"{w_ns}p":
            texts = [t.text for t in child.iter(f"{w_ns}t") if t.text]
            para = "".join(texts).strip()
            if not para:
                continue
            # Kiểm tra style Heading để gắn dấu ## giúp FtsRetriever chia mục thông minh
            p_style = child.find(f"{w_ns}pPr/{w_ns}pStyle")
            style_val = (p_style.attrib.get(f"{w_ns}val", "") if p_style is not None else "").lower()
            if style_val in ("heading1", "title"):
                lines.append(f"# {para}")
            elif style_val == "heading2":
                lines.append(f"## {para}")
            elif style_val in ("heading3", "heading4"):
                lines.append(f"### {para}")
            else:
                lines.append(para)
        elif child.tag == f"{w_ns}tbl":
            for tr in child.findall(f".//{w_ns}tr"):
                cells = []
                for tc in tr.findall(f"{w_ns}tc"):
                    cell_text = "".join(t.text for t in tc.iter(f"{w_ns}t") if t.text).strip()
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    lines.append(" | ".join(cells))
    return "\n\n".join(lines).strip()


def _extract_docx(data: bytes) -> str:
    try:
        import docx  # type: ignore

        doc = docx.Document(io.BytesIO(data))
        lines = []
        for p in doc.paragraphs:
            text = (p.text or "").strip()
            if not text:
                continue
            style_name = (getattr(p.style, "name", "") or "").lower()
            if "heading 1" in style_name or style_name == "title":
                lines.append(f"# {text}")
            elif "heading 2" in style_name:
                lines.append(f"## {text}")
            elif "heading 3" in style_name:
                lines.append(f"### {text}")
            else:
                lines.append(text)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
        return "\n\n".join(lines).strip()
    except ImportError:
        return _extract_docx_stdlib(data)


def _unescape_pdf_literal(raw: bytes) -> str:
    """Giải mã chuỗi PDF literal (...) và hỗ trợ UTF-16BE BOM nếu có."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 92 and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41, ord("\\"): 92}
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if 48 <= nxt <= 55:  # octal
                oct_digits = raw[i + 1 : i + 4]
                m = re.match(rb"[0-7]{1,3}", oct_digits)
                if m:
                    out.append(int(m.group(0), 8) & 0xFF)
                    i += 1 + len(m.group(0))
                    continue
            out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    b = bytes(out)
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="ignore")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("latin-1", errors="ignore")


def _extract_pdf_stdlib(data: bytes) -> str:
    """Parser PDF thuần Python gọn nhẹ (hỗ trợ stream không nén và FlateDecode) khi chưa cài pypdf."""
    chunks = []
    stream_re = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
    bt_re = re.compile(rb"BT(.*?)ET", re.DOTALL)
    token_re = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>")

    candidate_buffers = [data]
    for m in stream_re.finditer(data):
        raw_stream = m.group(1)
        try:
            candidate_buffers.append(zlib.decompress(raw_stream))
        except Exception:
            candidate_buffers.append(raw_stream)

    for buf in candidate_buffers:
        for bt in bt_re.finditer(buf):
            block = bt.group(1)
            parts = []
            for tok in token_re.finditer(block):
                val = tok.group(0)
                if val.startswith(b"(") and val.endswith(b")"):
                    txt = _unescape_pdf_literal(val[1:-1])
                    if txt.strip():
                        parts.append(txt)
                elif val.startswith(b"<") and val.endswith(b">"):
                    hex_clean = re.sub(rb"\s+", b"", val[1:-1])
                    if len(hex_clean) % 2 == 1:
                        hex_clean += b"0"
                    try:
                        hb = bytes.fromhex(hex_clean.decode("ascii"))
                        txt = hb[2:].decode("utf-16-be", errors="ignore") if hb.startswith(b"\xfe\xff") else hb.decode("utf-8", errors="ignore")
                        if txt.strip():
                            parts.append(txt)
                    except Exception:
                        pass
            if parts:
                line = "".join(parts).strip()
                if line and line not in chunks:
                    chunks.append(line)

    return "\n\n".join(chunks).strip()


def _extract_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(data))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"## Trang {idx}\n{text}")
        return "\n\n".join(pages).strip()
    except ImportError:
        return _extract_pdf_stdlib(data)


def extract_text_from_bytes(filename: str, data: bytes) -> str:
    """
    Trích xuất nội dung văn bản sạch từ bytes theo phần mở rộng tệp.
    """
    _, ext = validate_file_bytes(filename, data)
    if ext in (".md", ".txt"):
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("utf-8", errors="ignore")
    if ext == ".docx":
        return _extract_docx(data)
    if ext == ".pdf":
        return _extract_pdf(data)
    raise DocumentValidationError(f"Định dạng '{ext}' không được hỗ trợ.")


def extract_text_from_file(path: Path) -> str:
    """Đọc tệp từ đĩa và trích xuất văn bản."""
    data = path.read_bytes()
    return extract_text_from_bytes(path.name, data)
