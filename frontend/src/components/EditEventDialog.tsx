import React, { useState, useEffect, useRef } from 'react';

interface EditEventDialogProps {
  isOpen: boolean;
  initialData: {
    title?: string;
    start_time?: string;
    end_time?: string;
    attendees?: string[];
  };
  onClose: () => void;
  onSaveAndApprove: (editedArgs: {
    title: string;
    start_time: string;
    end_time: string;
    attendees: string[];
  }) => Promise<void>;
}

const isValidEmail = (email: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());

export const EditEventDialog: React.FC<EditEventDialogProps> = ({
  isOpen,
  initialData,
  onClose,
  onSaveAndApprove,
}) => {
  const [title, setTitle] = useState(initialData.title || '');
  const [startTime, setStartTime] = useState(initialData.start_time || '');
  const [endTime, setEndTime] = useState(initialData.end_time || '');
  const [attendeesText, setAttendeesText] = useState((initialData.attendees || []).join(', '));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const titleInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen) {
      setTitle(initialData.title || '');
      setStartTime(initialData.start_time || '');
      setEndTime(initialData.end_time || '');
      setAttendeesText((initialData.attendees || []).join(', '));
      setErrors({});
      setApiError(null);
      setTimeout(() => titleInputRef.current?.focus(), 50);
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!title.trim()) errs.title = 'Tên sự kiện không được để trống.';
    if (!startTime.trim()) errs.startTime = 'Thời gian bắt đầu không được để trống.';
    if (!endTime.trim()) errs.endTime = 'Thời gian kết thúc không được để trống.';

    if (startTime.trim() && endTime.trim()) {
      const s = Date.parse(startTime.trim().replace(' ', 'T'));
      const en = Date.parse(endTime.trim().replace(' ', 'T'));
      if (!Number.isNaN(s) && !Number.isNaN(en) && en <= s) {
        errs.endTime = 'Thời gian kết thúc phải sau thời gian bắt đầu.';
      }
    }

    const attendees = attendeesText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (attendees.length > 0 && !attendees.every(isValidEmail)) {
      errs.attendees = 'Danh sách người tham dự chứa email không đúng định dạng.';
    }

    if (Object.keys(errs).length > 0) {
      setErrors(errs);
      return;
    }

    setLoading(true);
    setApiError(null);
    try {
      await onSaveAndApprove({
        title: title.trim(),
        start_time: startTime.trim(),
        end_time: endTime.trim(),
        attendees,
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
        aria-label="Chỉnh sửa sự kiện lịch"
      >
        <div className="md-dialog-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span className="material-symbols-outlined" style={{ color: 'var(--md-primary)' }}>event</span>
            <h3>Chỉnh sửa sự kiện lịch trước khi duyệt</h3>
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
          <div className="md-form-field">
            <label htmlFor="edit-event-title">Tên sự kiện <span style={{ color: 'var(--md-error)' }}>*</span></label>
            <input
              id="edit-event-title"
              ref={titleInputRef}
              type="text"
              value={title}
              onChange={(e) => { setTitle(e.target.value); setErrors((p) => ({ ...p, title: '' })); }}
              placeholder="Ví dụ: Họp giao ban tuần"
              className={errors.title ? 'input-error' : ''}
              disabled={loading}
              aria-label="Tên sự kiện"
            />
            {errors.title && <span className="field-error-text">{errors.title}</span>}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
            <div className="md-form-field">
              <label htmlFor="edit-event-start">Bắt đầu <span style={{ color: 'var(--md-error)' }}>*</span></label>
              <input
                id="edit-event-start"
                type="text"
                value={startTime}
                onChange={(e) => { setStartTime(e.target.value); setErrors((p) => ({ ...p, startTime: '' })); }}
                placeholder="2026-12-04 09:00:00"
                className={errors.startTime ? 'input-error' : ''}
                disabled={loading}
                aria-label="Thời gian bắt đầu"
              />
              {errors.startTime && <span className="field-error-text">{errors.startTime}</span>}
            </div>

            <div className="md-form-field">
              <label htmlFor="edit-event-end">Kết thúc <span style={{ color: 'var(--md-error)' }}>*</span></label>
              <input
                id="edit-event-end"
                type="text"
                value={endTime}
                onChange={(e) => { setEndTime(e.target.value); setErrors((p) => ({ ...p, endTime: '' })); }}
                placeholder="2026-12-04 10:00:00"
                className={errors.endTime ? 'input-error' : ''}
                disabled={loading}
                aria-label="Thời gian kết thúc"
              />
              {errors.endTime && <span className="field-error-text">{errors.endTime}</span>}
            </div>
          </div>

          <div className="md-form-field">
            <label htmlFor="edit-event-attendees">Người tham dự (cách nhau bằng dấu phẩy)</label>
            <input
              id="edit-event-attendees"
              type="text"
              value={attendeesText}
              onChange={(e) => { setAttendeesText(e.target.value); setErrors((p) => ({ ...p, attendees: '' })); }}
              placeholder="minh.nguyen@company.com, lan.tran@company.com"
              className={errors.attendees ? 'input-error' : ''}
              disabled={loading}
              aria-label="Danh sách email người tham dự"
            />
            {errors.attendees && <span className="field-error-text">{errors.attendees}</span>}
          </div>

          <div className="md-dialog-actions">
            <button type="button" onClick={onClose} disabled={loading} className="btn-cancel">Hủy</button>
            <button type="submit" disabled={loading} className="btn-save-approve">
              {loading ? 'Đang tạo...' : 'Lưu và tạo sự kiện'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
