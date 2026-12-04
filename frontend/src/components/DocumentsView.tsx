import { useState, useEffect, useRef, useCallback } from 'react';
import { DocumentItem, SnackbarInfo } from '../types';
import { DocumentPreviewModal } from './DocumentPreviewModal';

interface DocumentsViewProps {
  apiCall: (url: string, options?: RequestInit) => Promise<Response>;
  searchQuery?: string;
  onNotify: (message: string, type?: SnackbarInfo['type']) => void;
  onAskAboutDoc: (filename: string) => void;
}

const ALLOWED_EXTS = ['.md', '.txt', '.pdf', '.docx'];
const MAX_BYTES = 10 * 1024 * 1024;

const formatSize = (bytes: number) => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
};

const extBadgeColors: Record<string, { bg: string; fg: string }> = {
  pdf: { bg: 'var(--md-error-container)', fg: 'var(--md-on-error-container)' },
  docx: { bg: 'var(--md-primary-container)', fg: 'var(--md-on-primary-container)' },
  md: { bg: 'var(--md-success-container)', fg: 'var(--md-on-success-container)' },
  txt: { bg: 'var(--md-surface-container-highest)', fg: 'var(--md-on-surface-variant)' },
};

const readFileAsBase64 = (file: File): Promise<string> =>
  new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = typeof reader.result === 'string' ? reader.result : '';
      resolve(res.includes(',') ? res.split(',')[1] : res);
    };
    reader.onerror = () => reject(new Error('Không thể đọc tệp từ máy.'));
    reader.readAsDataURL(file);
  });

export const DocumentsView = ({ apiCall, searchQuery = '', onNotify, onAskAboutDoc }: DocumentsViewProps) => {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [ragStatus, setRagStatus] = useState<{ search_mode: string; embedding_provider: string; indexed_vectors: number } | null>(null);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [previewState, setPreviewState] = useState<{ filename: string | null; content: string; totalChars: number; loading: boolean }>({
    filename: null, content: '', totalChars: 0, loading: false,
  });
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchDocs = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiCall('/documents');
      if (res.ok) {
        const data = await res.json();
        setDocs(data.documents || []);
        if (data.rag) setRagStatus(data.rag);
      }
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') onNotify('Không thể tải danh sách tài liệu.', 'error');
    } finally {
      setLoading(false);
    }
  }, [apiCall, onNotify]);

  useEffect(() => { fetchDocs(); }, [fetchDocs]);

  const handleUploadFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || uploading) return;
    const file = fileList[0];
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTS.some((ext) => lower.endsWith(ext))) {
      onNotify(`Định dạng không hỗ trợ. Chỉ chấp nhận: ${ALLOWED_EXTS.join(', ')}`, 'error');
      return;
    }
    if (file.size === 0 || file.size > MAX_BYTES) {
      onNotify('Tệp phải lớn hơn 0 byte và không vượt quá 10 MB.', 'error');
      return;
    }

    setUploading(true);
    try {
      const content_base64 = await readFileAsBase64(file);
      const res = await apiCall('/documents/upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: file.name, content_base64 }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `Tải lên thất bại (${res.status})`);
      onNotify(`✓ Đã tải lên "${data.document?.filename}" và lập chỉ mục ${data.document?.chunk_count || 0} đoạn RAG.`, 'success');
      await fetchDocs();
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') onNotify(e?.message || 'Tải lên tài liệu thất bại.', 'error');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handlePreview = async (filename: string) => {
    setPreviewState({ filename, content: '', totalChars: 0, loading: true });
    try {
      const res = await apiCall(`/documents/${encodeURIComponent(filename)}/preview`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Không thể xem trước tài liệu.');
      setPreviewState({ filename, content: data.content || '', totalChars: data.total_chars || 0, loading: false });
    } catch (e: any) {
      setPreviewState({ filename: null, content: '', totalChars: 0, loading: false });
      if (e?.message !== '401_UNAUTHORIZED') onNotify(e?.message || 'Xem trước thất bại.', 'error');
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await apiCall(`/documents/${encodeURIComponent(deleteTarget)}`, { method: 'DELETE' });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || 'Không thể xóa tài liệu.');
      }
      onNotify(`Đã xóa tài liệu "${deleteTarget}" khỏi kho RAG.`, 'info');
      setDeleteTarget(null);
      await fetchDocs();
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') onNotify(e?.message || 'Xóa tài liệu thất bại.', 'error');
    } finally {
      setDeleting(false);
    }
  };

  const handleReindex = async () => {
    setLoading(true);
    try {
      const res = await apiCall('/documents/reindex', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Lập chỉ mục lại thất bại.');
      setDocs(data.documents || []);
      if (data.rag) setRagStatus(data.rag);
      onNotify(`Đã lập chỉ mục lại toàn bộ kho tài liệu (${data.indexed_chunks || 0} đoạn).`, 'success');
    } catch (e: any) {
      if (e?.message !== '401_UNAUTHORIZED') onNotify(e?.message || 'Lỗi lập chỉ mục lại.', 'error');
    } finally {
      setLoading(false);
    }
  };

  const q = searchQuery.trim().toLowerCase();
  const visibleDocs = q ? docs.filter((d) => d.filename.toLowerCase().includes(q) || d.extension.includes(q)) : docs;

  return (
    <div style={{ maxWidth: '960px', margin: '0 auto', width: '100%', padding: '24px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <h2 style={{ fontSize: '20px', fontWeight: 600, color: 'var(--md-on-surface)' }}>Kho tài liệu nội bộ (RAG)</h2>
            {ragStatus && (
              <span style={{ fontSize: '11px', fontWeight: 500, padding: '2px 8px', borderRadius: 'var(--radius-full)', backgroundColor: 'var(--md-primary-container)', color: 'var(--md-on-primary-container)' }}>
                {ragStatus.search_mode === 'hybrid' ? 'Hybrid FTS5 + Vector' : ragStatus.search_mode.toUpperCase()} · {ragStatus.embedding_provider} ({ragStatus.indexed_vectors} vector)
              </span>
            )}
          </div>
          <p style={{ fontSize: '13px', color: 'var(--md-on-surface-variant)' }}>
            Tải lên quy trình, chính sách (.md, .txt, .pdf, .docx) để trợ lý tra cứu và trích dẫn nguồn chính xác
          </p>
        </div>
        <button type="button" onClick={handleReindex} disabled={loading || uploading} style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '8px 14px', borderRadius: 'var(--radius-full)', border: '1px solid var(--md-outline)', backgroundColor: 'var(--md-surface)', color: 'var(--md-primary)', fontSize: '13px', fontWeight: 500 }}>
          <span className="material-symbols-outlined" style={{ fontSize: '18px' }}>sync</span>
          Lập chỉ mục lại
        </button>
      </div>

      {/* Dropzone tải lên */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => { e.preventDefault(); setDragOver(false); handleUploadFiles(e.dataTransfer.files); }}
        onClick={() => !uploading && fileInputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if ((e.key === 'Enter' || e.key === ' ') && !uploading) fileInputRef.current?.click(); }}
        aria-label="Tải lên tài liệu nội bộ"
        style={{
          padding: '24px 16px',
          borderRadius: 'var(--radius-lg)',
          border: `2px dashed ${dragOver ? 'var(--md-primary)' : 'var(--md-outline)'}`,
          backgroundColor: dragOver ? 'var(--md-primary-container)' : 'var(--md-surface)',
          textAlign: 'center',
          cursor: uploading ? 'wait' : 'pointer',
          transition: 'all var(--transition-fast)',
        }}
      >
        <input ref={fileInputRef} type="file" accept=".md,.txt,.pdf,.docx" style={{ display: 'none' }} onChange={(e) => handleUploadFiles(e.target.files)} />
        <span className="material-symbols-outlined" style={{ fontSize: '36px', color: 'var(--md-primary)' }}>
          {uploading ? 'progress_activity' : 'upload_file'}
        </span>
        <div style={{ fontSize: '14.5px', fontWeight: 600, color: 'var(--md-on-surface)', marginTop: '6px' }}>
          {uploading ? 'Đang trích xuất & lập chỉ mục RAG...' : 'Kéo thả tệp vào đây hoặc bấm để chọn tài liệu'}
        </div>
        <div style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', marginTop: '4px' }}>
          Hỗ trợ: PDF, DOCX, Markdown (.md), Văn bản (.txt) — tối đa 10 MB
        </div>
      </div>

      {/* Danh sách tài liệu */}
      <div style={{ backgroundColor: 'var(--md-surface)', borderRadius: 'var(--radius-md)', border: '1px solid var(--md-outline-variant)', boxShadow: 'var(--elevation-1)', overflow: 'hidden' }}>
        {visibleDocs.length === 0 ? (
          <div style={{ padding: '32px', textAlign: 'center', color: 'var(--md-on-surface-variant)', fontSize: '13.5px' }}>
            {loading ? 'Đang tải danh sách tài liệu...' : 'Chưa có tài liệu nào phù hợp.'}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            {visibleDocs.map((doc) => {
              const badge = extBadgeColors[doc.extension] || extBadgeColors.txt;
              return (
                <div key={doc.filename} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', padding: '14px 16px', borderBottom: '1px solid var(--md-outline-variant)', flexWrap: 'wrap' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0, flex: '1 1 260px' }}>
                    <span style={{ padding: '4px 8px', borderRadius: 'var(--radius-sm)', backgroundColor: badge.bg, color: badge.fg, fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', minWidth: '44px', textAlign: 'center' }}>
                      {doc.extension}
                    </span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '14px', color: 'var(--md-on-surface)', wordBreak: 'break-all' }}>{doc.filename}</strong>
                        {doc.is_sample && (
                          <span style={{ fontSize: '10.5px', padding: '1px 7px', borderRadius: 'var(--radius-full)', backgroundColor: 'var(--md-surface-container)', color: 'var(--md-on-surface-variant)' }}>
                            Tài liệu mẫu
                          </span>
                        )}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', marginTop: '2px' }}>
                        {formatSize(doc.size_bytes)} • {doc.chunk_count} đoạn RAG
                      </div>
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <button type="button" onClick={() => handlePreview(doc.filename)} style={{ padding: '6px 12px', borderRadius: 'var(--radius-full)', border: '1px solid var(--md-outline)', color: 'var(--md-on-surface)', fontSize: '12.5px', fontWeight: 500 }}>
                      Xem
                    </button>
                    <button type="button" onClick={() => onAskAboutDoc(doc.filename)} style={{ padding: '6px 12px', borderRadius: 'var(--radius-full)', backgroundColor: 'var(--md-primary-container)', color: 'var(--md-on-primary-container)', fontSize: '12.5px', fontWeight: 500 }}>
                      Hỏi AI
                    </button>
                    <button type="button" onClick={() => setDeleteTarget(doc.filename)} aria-label={`Xóa ${doc.filename}`} style={{ padding: '6px 10px', borderRadius: 'var(--radius-full)', color: 'var(--md-error)', fontSize: '12.5px', fontWeight: 500 }}>
                      Xóa
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <DocumentPreviewModal {...previewState} onClose={() => setPreviewState({ filename: null, content: '', totalChars: 0, loading: false })} />

      {deleteTarget && (
        <div className="md-dialog-overlay" onClick={() => !deleting && setDeleteTarget(null)} role="presentation">
          <div className="md-dialog-surface" style={{ maxWidth: '420px', padding: '24px' }} onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label="Xác nhận xóa tài liệu">
            <h3 style={{ margin: '0 0 8px 0', fontSize: '17px' }}>Xóa tài liệu "{deleteTarget}"?</h3>
            <p style={{ margin: '0 0 20px 0', fontSize: '13.5px', color: 'var(--md-on-surface-variant)', lineHeight: 1.5 }}>
              Tài liệu sẽ bị xóa khỏi thư mục lưu trữ và chỉ mục tìm kiếm RAG ngay lập tức.
            </p>
            <div className="md-dialog-actions">
              <button type="button" disabled={deleting} onClick={() => setDeleteTarget(null)} className="btn-cancel">Hủy</button>
              <button type="button" disabled={deleting} onClick={handleConfirmDelete} className="btn-save-approve" style={{ backgroundColor: 'var(--md-error)', color: '#ffffff' }}>
                {deleting ? 'Đang xóa...' : 'Xác nhận xóa'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
