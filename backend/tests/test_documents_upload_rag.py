"""
backend/tests/test_documents_upload_rag.py
Kiểm thử Tính năng 2/3: Quản lý & Upload tài liệu nội bộ (.md, .txt, .pdf, .docx) + RAG FTS5.
"""
import base64
import io
import os
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from fastapi import HTTPException
from starlette.requests import Request

from app.db import get_connection, init_db
from app.documents_router import (
    UploadDocumentRequest,
    delete_document,
    list_documents,
    preview_document,
    reindex_documents,
    upload_document,
)
from app.rag.extractor import MAX_FILE_SIZE_BYTES
from app.tools.docs import search_documents_handler


def _make_req(method: str = "POST", headers: dict | None = None) -> Request:
    hdrs = headers if headers is not None else {"X-Requested-With": "XMLHttpRequest", "Origin": "http://localhost:5173"}
    scope = {
        "type": "http",
        "method": method,
        "path": "/documents/upload",
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in hdrs.items()],
    }
    return Request(scope)


def _build_minimal_docx(heading: str, paragraph: str, table_row: list[str]) -> bytes:
    """Tạo tệp DOCX nhị phân hợp lệ (ZIP + word/document.xml) chứa tiêu đề, đoạn văn và bảng."""
    cells_xml = "".join(
        f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>" for cell in table_row
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        f'<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>{heading}</w:t></w:r></w:p>'
        f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>"
        f"<w:tbl><w:tr>{cells_xml}</w:tr></w:tbl>"
        "</w:body>"
        "</w:document>"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _build_minimal_pdf(text_lines: list[str]) -> bytes:
    """Tạo tệp PDF 1.4 hợp lệ có stream nén FlateDecode chứa văn bản."""
    ops = ["BT", "/F1 12 Tf"]
    for line in text_lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"({escaped}) Tj")
    ops.append("ET")
    stream_bytes = zlib.compress("\n".join(ops).encode("utf-8"))
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Length " + str(len(stream_bytes)).encode("ascii") + b" /Filter /FlateDecode >>\n"
        b"stream\n" + stream_bytes + b"\nendstream\nendobj\n%%EOF\n"
    )


USER_A = {"id": 77, "email": "alice@company.com", "name": "Alice"}


class TestDocumentsUploadRag(unittest.TestCase):
    def setUp(self):
        self.orig_env = {k: os.environ.get(k) for k in ("DATABASE_PATH", "DOCS_DIR", "APP_BASE_URL")}
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "docs_test.db")
        self.docs_dir = os.path.join(self.temp_dir.name, "docs")
        os.makedirs(self.docs_dir, exist_ok=True)

        os.environ["DATABASE_PATH"] = self.db_path
        os.environ["DOCS_DIR"] = self.docs_dir
        os.environ["APP_BASE_URL"] = "http://localhost:5173"
        init_db(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()
        for k, v in self.orig_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def test_1_upload_md_and_txt_indexes_immediately_and_searchable_rag(self):
        """Upload .md và .txt -> lập chỉ mục ngay và tìm được cả có dấu lẫn không dấu."""
        md_content = "# Quy định thưởng cuối năm\n\n## Mức thưởng Tết\nNhân viên chính thức nhận tối thiểu 1 tháng lương thứ 13."
        payload = UploadDocumentRequest(
            filename="thuong_cuoi_nam.md",
            content_base64=base64.b64encode(md_content.encode("utf-8")).decode("ascii"),
        )
        res = upload_document(payload, _user=USER_A, req=_make_req())
        self.assertTrue(res["success"])
        self.assertEqual(res["document"]["filename"], "thuong_cuoi_nam.md")
        self.assertGreaterEqual(res["document"]["chunk_count"], 1)

        # Kiểm tra danh sách
        listed = list_documents(_user=USER_A)
        self.assertEqual(len(listed["documents"]), 1)

        # Tìm RAG bằng từ khóa không dấu
        rag_res = search_documents_handler("thuong tet luong thu 13")
        self.assertGreater(rag_res["count"], 0)
        self.assertEqual(rag_res["documents"][0]["filename"], "thuong_cuoi_nam.md")

    def test_2_upload_real_docx_preserves_headings_tables_and_rag_retrieval(self):
        """Upload .docx nhị phân thật -> trích xuất heading, đoạn văn, bảng và tìm thấy qua RAG."""
        docx_bytes = _build_minimal_docx(
            heading="Quy trình cấp phát thiết bị laptop",
            paragraph="Nhân sự mới được cấp laptop văn phòng trong vòng 3 ngày làm việc kể từ ngày nhận việc.",
            table_row=["Bộ phận Kỹ thuật", "MacBook Pro 14", "Hạn mức 45 triệu"],
        )
        payload = UploadDocumentRequest(
            filename="cap_phat_thiet_bi.docx",
            content_base64=base64.b64encode(docx_bytes).decode("ascii"),
        )
        res = upload_document(payload, _user=USER_A, req=_make_req())
        self.assertTrue(res["success"])
        self.assertEqual(res["document"]["extension"], "docx")
        self.assertGreaterEqual(res["document"]["chunk_count"], 1)

        prev = preview_document("cap_phat_thiet_bi.docx", _user=USER_A)
        self.assertIn("## Quy trình cấp phát thiết bị laptop", prev["content"])
        self.assertIn("MacBook Pro 14", prev["content"])

        rag = search_documents_handler("cap phat thiet bi laptop")
        self.assertGreater(rag["count"], 0)
        self.assertEqual(rag["documents"][0]["filename"], "cap_phat_thiet_bi.docx")
        self.assertEqual(rag["documents"][0]["section"], "Quy trình cấp phát thiết bị laptop")

    def test_3_upload_real_pdf_flatedecode_and_searchable_rag(self):
        """Upload .pdf nén FlateDecode -> trích xuất văn bản, xem trước và tìm thấy qua RAG."""
        pdf_bytes = _build_minimal_pdf([
            "Huong dan dang ky the gui xe ham B2",
            "Phi gui xe may hang thang duoc cong ty ho tro 100 phan tram.",
        ])
        payload = UploadDocumentRequest(
            filename="the_gui_xe.pdf",
            content_base64=base64.b64encode(pdf_bytes).decode("ascii"),
        )
        res = upload_document(payload, _user=USER_A, req=_make_req())
        self.assertTrue(res["success"])
        self.assertEqual(res["document"]["extension"], "pdf")
        self.assertGreaterEqual(res["document"]["chunk_count"], 1)

        prev = preview_document("the_gui_xe.pdf", _user=USER_A)
        self.assertIn("ham B2", prev["content"])

        rag = search_documents_handler("gui xe ham B2")
        self.assertGreater(rag["count"], 0)
        self.assertEqual(rag["documents"][0]["filename"], "the_gui_xe.pdf")

    def test_4_security_path_traversal_bad_extensions_and_fake_magic_bytes_rejected(self):
        """Chặn Path Traversal, định dạng cấm (.exe/.py/.html), PDF giả mạo, DOCX hỏng và byte null."""
        valid_b64 = base64.b64encode(b"Noi dung thu nghiem hop le").decode("ascii")

        for bad_name in ("../evil.md", "..\\evil.txt", "/etc/passwd.txt", "virus.exe", "run.py", "xss.html"):
            with self.assertRaises(HTTPException) as ctx:
                upload_document(UploadDocumentRequest(filename=bad_name, content_base64=valid_b64), _user=USER_A, req=_make_req())
            self.assertEqual(ctx.exception.status_code, 400, f"Phải chặn '{bad_name}'")

        # PDF giả mạo không có header %PDF-
        with self.assertRaises(HTTPException) as ctx_pdf:
            upload_document(UploadDocumentRequest(filename="fake.pdf", content_base64=valid_b64), _user=USER_A, req=_make_req())
        self.assertEqual(ctx_pdf.exception.status_code, 400)

        # DOCX giả mạo (zip thiếu word/document.xml)
        bad_zip = io.BytesIO()
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("hello.txt", "not a docx")
        with self.assertRaises(HTTPException) as ctx_docx:
            upload_document(
                UploadDocumentRequest(filename="fake.docx", content_base64=base64.b64encode(bad_zip.getvalue()).decode("ascii")),
                _user=USER_A,
                req=_make_req(),
            )
        self.assertEqual(ctx_docx.exception.status_code, 400)

        # TXT chứa null byte
        with self.assertRaises(HTTPException) as ctx_bin:
            upload_document(
                UploadDocumentRequest(filename="binary.txt", content_base64=base64.b64encode(b"abc\x00def").decode("ascii")),
                _user=USER_A,
                req=_make_req(),
            )
        self.assertEqual(ctx_bin.exception.status_code, 400)

    def test_5_oversized_file_rejected_with_413(self):
        """Tệp vượt quá 10 MB phải bị từ chối bằng HTTP 413 và không ghi ra ổ đĩa."""
        too_big = b"A" * (MAX_FILE_SIZE_BYTES + 1024)
        payload = UploadDocumentRequest(
            filename="qua_lon.txt",
            content_base64=base64.b64encode(too_big).decode("ascii"),
        )
        with self.assertRaises(HTTPException) as ctx:
            upload_document(payload, _user=USER_A, req=_make_req())
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertFalse((Path(self.docs_dir) / "qua_lon.txt").exists())

    def test_6_delete_document_purges_disk_fts5_and_records_audit_log(self):
        """Xóa tài liệu phải xóa file, gỡ sạch khỏi FTS5 và ghi DOCUMENT_UPLOADED/DOCUMENT_DELETED vào audit_log."""
        content = "# Quy chế làm việc từ xa\nNhân viên được phép làm việc từ xa tối đa 2 ngày mỗi tuần."
        upload_document(
            UploadDocumentRequest(filename="remote_work.md", content_base64=base64.b64encode(content.encode("utf-8")).decode("ascii")),
            _user=USER_A,
            req=_make_req(),
        )
        self.assertGreater(search_documents_handler("lam viec tu xa")["count"], 0)

        del_res = delete_document("remote_work.md", _user=USER_A, req=_make_req("DELETE"))
        self.assertTrue(del_res["success"])
        self.assertFalse((Path(self.docs_dir) / "remote_work.md").exists())
        self.assertEqual(search_documents_handler("lam viec tu xa")["count"], 0)

        with get_connection(self.db_path) as conn:
            types = [r["action_type"] for r in conn.execute("SELECT action_type FROM audit_log WHERE user_id = ?", (USER_A["id"],)).fetchall()]
        self.assertIn("DOCUMENT_UPLOADED", types)
        self.assertIn("DOCUMENT_DELETED", types)

    def test_7_csrf_enforced_on_upload_delete_and_reindex(self):
        """Các thao tác ghi tài liệu thiếu X-Requested-With hoặc sai Origin đều bị 403."""
        bad_req = _make_req("POST", headers={})
        valid_b64 = base64.b64encode(b"hello").decode("ascii")

        with self.assertRaises(HTTPException) as c1:
            upload_document(UploadDocumentRequest(filename="a.txt", content_base64=valid_b64), _user=USER_A, req=bad_req)
        self.assertEqual(c1.exception.status_code, 403)

        with self.assertRaises(HTTPException) as c2:
            delete_document("a.txt", _user=USER_A, req=bad_req)
        self.assertEqual(c2.exception.status_code, 403)

        with self.assertRaises(HTTPException) as c3:
            reindex_documents(_user=USER_A, req=bad_req)
        self.assertEqual(c3.exception.status_code, 403)

    def test_8_reindex_purges_stale_entries_after_manual_disk_removal(self):
        """Khi tệp bị xóa thủ công khỏi đĩa, gọi reindex sẽ dọn sạch bản ghi thừa trong chỉ mục FTS5."""
        content = "# Chính sách đào tạo\nCông ty tài trợ 5 triệu đồng mỗi năm cho khóa học chuyên môn."
        upload_document(
            UploadDocumentRequest(filename="dao_tao.md", content_base64=base64.b64encode(content.encode("utf-8")).decode("ascii")),
            _user=USER_A,
            req=_make_req(),
        )
        self.assertGreater(search_documents_handler("khoa hoc chuyen mon")["count"], 0)

        # Xóa trực tiếp trên ổ đĩa không qua API
        (Path(self.docs_dir) / "dao_tao.md").unlink()
        reindex_documents(_user=USER_A, req=_make_req())

        self.assertEqual(search_documents_handler("khoa hoc chuyen mon")["count"], 0)


if __name__ == "__main__":
    unittest.main()
