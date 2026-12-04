import { useEffect } from 'react';

interface DocumentPreviewModalProps {
  filename: string | null;
  content: string;
  totalChars: number;
  loading: boolean;
  onClose: () => void;
}

export const DocumentPreviewModal = ({
  filename,
  content,
  totalChars,
  loading,
  onClose,
}: DocumentPreviewModalProps) => {
  useEffect(() => {
    if (!filename) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [filename, onClose]);

  if (!filename) return null;

  return (
    <div className="md-dialog-overlay" onClick={onClose} role="presentation">
      <div
        className="md-dialog-surface"
        style={{ maxWidth: '720px' }}
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={`Xem trước ${filename}`}
      >
        <div className="md-dialog-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
            <span className="material-symbols-outlined" style={{ color: 'var(--md-primary)' }}>description</span>
            <h3 style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{filename}</h3>
          </div>
          <button type="button" onClick={onClose} aria-label="Đóng" className="md-dialog-close-btn">
            <span className="material-symbols-outlined">close</span>
          </button>
        </div>

        <div style={{ padding: '16px 24px', overflowY: 'auto', maxHeight: '65vh' }}>
          {loading ? (
            <div style={{ textAlign: 'center', padding: '24px', color: 'var(--md-on-surface-variant)', fontSize: '13.5px' }}>
              Đang trích xuất nội dung tài liệu...
            </div>
          ) : (
            <>
              <div style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', marginBottom: '10px' }}>
                Tổng độ dài văn bản trích xuất: <strong>{totalChars.toLocaleString('vi-VN')}</strong> ký tự
              </div>
              <pre style={{
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                fontFamily: 'inherit',
                fontSize: '13.5px',
                lineHeight: 1.6,
                backgroundColor: 'var(--md-surface-container-low)',
                padding: '14px 16px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid var(--md-outline-variant)',
                margin: 0,
              }}>
                {content}
              </pre>
            </>
          )}
        </div>

        <div style={{ padding: '12px 24px', borderTop: '1px solid var(--md-outline-variant)', display: 'flex', justifyContent: 'flex-end' }}>
          <button type="button" onClick={onClose} className="btn-save-approve">Đóng</button>
        </div>
      </div>
    </div>
  );
};
