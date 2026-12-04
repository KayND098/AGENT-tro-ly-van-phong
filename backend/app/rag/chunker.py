"""
backend/app/rag/chunker.py
Phân đoạn tài liệu theo ngữ nghĩa & cấu trúc (Semantic / Structure-Aware Chunking):
- Tôn trọng ranh giới tiêu đề Markdown (#, ##, ###, ####) và tiêu đề mục đánh số trong PDF/DOCX/TXT.
- Tách theo đoạn văn (\n\n) và ranh giới câu (. ! ? …) thay vì cắt ngang giữa câu.
- Hỗ trợ vùng chồng lấp (overlap) giữa các chunk liền kề trong cùng một mục để giữ trọn ngữ cảnh.
"""
import re
from typing import Any, Dict, List

DEFAULT_CHUNK_SIZE = 700
DEFAULT_CHUNK_OVERLAP = 120

_HEADING_MD_RE = re.compile(r"^(#{2,4})\s+(.+)$")
_DOC_TITLE_RE = re.compile(r"^#\s+(.+)$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")


def _split_long_paragraph(paragraph: str, max_chars: int, overlap: int) -> List[str]:
    """Tách đoạn văn dài theo ranh giới câu, có vùng chồng lấp (overlap) hợp lý."""
    text = paragraph.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if len(sentences) <= 1:
        # Không có dấu câu rõ ràng -> tách theo ranh giới từ
        words = text.split()
        pieces: List[str] = []
        buf: List[str] = []
        buf_len = 0
        for w in words:
            add_len = len(w) + (1 if buf else 0)
            if buf and buf_len + add_len > max_chars:
                pieces.append(" ".join(buf))
                # Giữ lại một phần cuối làm overlap
                overlap_words: List[str] = []
                ov_len = 0
                for prev_w in reversed(buf):
                    if ov_len + len(prev_w) + 1 > overlap:
                        break
                    overlap_words.insert(0, prev_w)
                    ov_len += len(prev_w) + 1
                buf = overlap_words + [w]
                buf_len = sum(len(x) for x in buf) + max(0, len(buf) - 1)
            else:
                buf.append(w)
                buf_len += add_len
        if buf:
            pieces.append(" ".join(buf))
        return pieces

    pieces = []
    current_sents: List[str] = []
    current_len = 0

    for sent in sentences:
        add_len = len(sent) + (1 if current_sents else 0)
        if current_sents and current_len + add_len > max_chars:
            pieces.append(" ".join(current_sents))
            # Giữ các câu cuối của chunk trước trong giới hạn overlap
            overlap_sents: List[str] = []
            ov_len = 0
            for prev_s in reversed(current_sents):
                if ov_len + len(prev_s) + 1 > overlap and overlap_sents:
                    break
                if len(prev_s) <= overlap * 1.5:
                    overlap_sents.insert(0, prev_s)
                    ov_len += len(prev_s) + 1
                else:
                    break
            current_sents = overlap_sents + [sent]
            current_len = sum(len(s) for s in current_sents) + max(0, len(current_sents) - 1)
        else:
            current_sents.append(sent)
            current_len += add_len

    if current_sents:
        pieces.append(" ".join(current_sents))

    return pieces


def _pack_paragraphs(paragraphs: List[str], max_chars: int, overlap: int) -> List[str]:
    """Gộp các đoạn văn ngắn thành chunk tối ưu và giữ overlap giữa các chunk trong cùng mục."""
    expanded: List[str] = []
    for p in paragraphs:
        p_clean = p.strip()
        if not p_clean:
            continue
        if len(p_clean) > max_chars:
            expanded.extend(_split_long_paragraph(p_clean, max_chars=max_chars, overlap=overlap))
        else:
            expanded.append(p_clean)

    if not expanded:
        return []

    chunks: List[str] = []
    buf: List[str] = []
    buf_len = 0

    for unit in expanded:
        sep_len = 2 if buf else 0
        if buf and buf_len + sep_len + len(unit) > max_chars:
            chunk_text = "\n\n".join(buf).strip()
            if chunk_text:
                chunks.append(chunk_text)
            # Tạo overlap từ phần cuối của chunk vừa đóng nếu đủ ngắn
            if overlap > 0 and chunk_text:
                tail = chunk_text[-overlap:].strip()
                # Căn về đầu từ gần nhất để không cắt ngang chữ
                if len(chunk_text) > overlap and " " in tail:
                    tail = tail.split(" ", 1)[1].strip()
                if tail and len(tail) + 2 + len(unit) <= max_chars:
                    buf = [tail, unit]
                    buf_len = len(tail) + 2 + len(unit)
                else:
                    buf = [unit]
                    buf_len = len(unit)
            else:
                buf = [unit]
                buf_len = len(unit)
        else:
            buf.append(unit)
            buf_len += sep_len + len(unit)

    if buf:
        chunk_text = "\n\n".join(buf).strip()
        if chunk_text:
            chunks.append(chunk_text)

    return chunks


def semantic_chunk_document(
    filename: str,
    content: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> List[Dict[str, Any]]:
    """
    Phân đoạn tài liệu theo cấu trúc mục + ranh giới đoạn/câu kèm overlap.
    Trả về danh sách dict: {filename, section, chunk_index, content}.
    """
    if not content or not content.strip():
        return []

    max_chars = max(200, int(chunk_size))
    overlap = max(0, min(int(chunk_overlap), max_chars // 2))

    # Tách tài liệu thành các mục (section, raw_text)
    sections: List[tuple[str, List[str]]] = []
    current_section = "Nội dung chung"
    current_lines: List[str] = []

    for line in content.splitlines():
        stripped = line.strip()
        md_heading = _HEADING_MD_RE.match(stripped)
        if md_heading:
            if current_lines:
                sections.append((current_section, current_lines))
                current_lines = []
            current_section = md_heading.group(2).strip()
            continue

        doc_title = _DOC_TITLE_RE.match(stripped)
        if doc_title:
            current_lines.append(doc_title.group(1).strip())
            continue

        current_lines.append(line)

    if current_lines:
        sections.append((current_section, current_lines))

    results: List[Dict[str, Any]] = []
    chunk_idx = 0

    for section_name, lines in sections:
        raw_section = "\n".join(lines).strip()
        if not raw_section:
            continue
        # Tách đoạn theo dòng trống
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", raw_section) if p.strip()]
        packed = _pack_paragraphs(paragraphs, max_chars=max_chars, overlap=overlap)
        for text in packed:
            results.append({
                "filename": filename,
                "section": section_name,
                "chunk_index": chunk_idx,
                "content": text,
            })
            chunk_idx += 1

    return results
