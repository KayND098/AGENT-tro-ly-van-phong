import React, { useState, useEffect, useRef } from 'react';

interface EditCellsDialogProps {
  isOpen: boolean;
  initialData: {
    sheet_name?: string;
    range_name?: string;
    values?: any[][];
  };
  onClose: () => void;
  onSaveAndApprove: (editedArgs: {
    sheet_name: string;
    range_name: string;
    values: string[][];
  }) => Promise<void>;
}

const RANGE_RE = /^[A-Za-z]{1,3}\d+(:[A-Za-z]{1,3}\d+)?$/;

const serializeValues = (values?: any[][]): string => {
  if (!Array.isArray(values) || values.length === 0) return '';
  return values.map((row) => (Array.isArray(row) ? row.map((c) => String(c ?? '')).join(', ') : String(row))).join('\n');
};

const parseValues = (raw: string): string[][] => {
  return raw
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => line.split(',').map((cell) => cell.trim()));
};

export const EditCellsDialog: React.FC<EditCellsDialogProps> = ({
  isOpen,
  initialData,
  onClose,
  onSaveAndApprove,
}) => {
  const [sheetName, setSheetName] = useState(initialData.sheet_name || '');
  const [rangeName, setRangeName] = useState(initialData.range_name || '');
  const [valuesText, setValuesText] = useState(serializeValues(initialData.values));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const sheetInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen) {
      setSheetName(initialData.sheet_name || '');
      setRangeName(initialData.range_name || '');
      setValuesText(serializeValues(initialData.values));
      setErrors({});
      setApiError(null);
      setTimeout(() => sheetInputRef.current?.focus(), 50);
    }
  }, [isOpen, initialData]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !loading) onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, loading, onClose]);

  if (!isOpen) return null;

  const parsedRows = parseValues(valuesText);
  const maxCols = parsedRows.reduce((acc, r) => Math.max(acc, r.length), 0);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!sheetName.trim()) errs.sheetName = 'Tên sheet không được để trống.';
    if (!rangeName.trim()) errs.rangeName = 'Dải ô không được để trống.';
    else if (!RANGE_RE.test(rangeName.trim())) errs.rangeName = 'Dải ô không đúng định dạng (ví dụ: A2:D2 hoặc B5).';
    if (parsedRows.length === 0) errs.values = 'Vui lòng nhập ít nhất 1 dòng dữ liệu.';

    if (Object.keys(errs).length > 0) {
      setErrors(errs);
      return;
    }

    setLoading(true);
    setApiError(null);
    try {
      await onSaveAndApprove({
        sheet_name: sheetName.trim(),
        range_name: rangeName.trim().toUpperCase(),
        values: parsedRows,
      });
      onClose();
    } catch (err: any) {
      if (err?.status === 422) {
        setApiError(err.message || 'Lỗi kiểm tra dữ liệu từ máy chủ (422)');
      } else {
        onClose();
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="md-dialog-overlay" onClick={() => !loading && onClose()} role="presentation">
      <div
        className="md-dialog-surface"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Chỉnh sửa dữ liệu cập nhật sheet"
      >
        <div className="md-dialog-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span className="material-symbols-outlined" style={{ color: 'var(--md-primary)' }}>table_chart</span>
            <h3>Chỉnh sửa cập nhật ô sheet trước khi duyệt</h3>
          </div>
          <button type="button" onClick={onClose} disabled={loading} aria-label="Đóng" className="md-dialog-close-btn">
            <span className="material-symbols-outlined">close</span>
          </button>
        </div>

        {apiError && (
          <div className="md-dialog-error-banner" role="alert">
            <span className="material-symbols-outlined" style={{ fontSize: '18px' }}>error</span>
            <span>{apiError}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="md-dialog-form">
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
            <div className="md-form-field">
              <label htmlFor="edit-cells-sheet">Tên sheet <span style={{ color: 'var(--md-error)' }}>*</span></label>
              <input
                id="edit-cells-sheet"
                ref={sheetInputRef}
                type="text"
                value={sheetName}
                onChange={(e) => { setSheetName(e.target.value); setErrors((p) => ({ ...p, sheetName: '' })); }}
                placeholder="Ví dụ: Doanh thu"
                className={errors.sheetName ? 'input-error' : ''}
                disabled={loading}
                aria-label="Tên sheet"
              />
              {errors.sheetName && <span className="field-error-text">{errors.sheetName}</span>}
            </div>

            <div className="md-form-field">
              <label htmlFor="edit-cells-range">Dải ô (Range) <span style={{ color: 'var(--md-error)' }}>*</span></label>
              <input
                id="edit-cells-range"
                type="text"
                value={rangeName}
                onChange={(e) => { setRangeName(e.target.value); setErrors((p) => ({ ...p, rangeName: '' })); }}
                placeholder="Ví dụ: A2:D2"
                className={errors.rangeName ? 'input-error' : ''}
                disabled={loading}
                aria-label="Dải ô cần cập nhật"
              />
              {errors.rangeName && <span className="field-error-text">{errors.rangeName}</span>}
            </div>
          </div>

          <div className="md-form-field">
            <label htmlFor="edit-cells-values">
              Dữ liệu mới (mỗi dòng 1 hàng, các cột cách nhau bởi dấu phẩy) <span style={{ color: 'var(--md-error)' }}>*</span>
            </label>
            <textarea
              id="edit-cells-values"
              rows={4}
              value={valuesText}
              onChange={(e) => { setValuesText(e.target.value); setErrors((p) => ({ ...p, values: '' })); }}
              placeholder="DH001, Công ty Alpha, 16500000, Đã thanh toán"
              className={errors.values ? 'input-error' : ''}
              disabled={loading}
              aria-label="Dữ liệu ô mới"
            />
            {errors.values && <span className="field-error-text">{errors.values}</span>}
          </div>

          <div style={{
            padding: '10px 14px',
            backgroundColor: 'var(--md-surface-container)',
            borderRadius: 'var(--radius-sm)',
            borderLeft: '3px solid var(--md-warning)',
            fontSize: '13px',
          }}>
            Sẽ ghi đè <strong>{parsedRows.length}</strong> dòng × <strong>{maxCols}</strong> cột tại vùng{' '}
            <strong>{rangeName.trim().toUpperCase() || '...'}</strong> của sheet "<strong>{sheetName.trim() || '...'}</strong>".
          </div>

          <div className="md-dialog-actions">
            <button type="button" onClick={onClose} disabled={loading} className="btn-cancel">Hủy</button>
            <button type="submit" disabled={loading} className="btn-save-approve">
              {loading ? 'Đang cập nhật...' : 'Lưu và cập nhật'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
