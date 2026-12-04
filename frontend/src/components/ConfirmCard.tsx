import { useState, useEffect } from 'react';
import { PendingAction, User } from '../types';
import { ActionPreviewContent } from './ActionPreviewContent';
import { EditEmailDialog } from './EditEmailDialog';
import { EditSheetDialog } from './EditSheetDialog';
import { EditEventDialog } from './EditEventDialog';
import { EditCellsDialog } from './EditCellsDialog';

interface ConfirmCardProps {
  action: PendingAction;
  user?: User | null;
  onApprove: (actionId: string, editedArgs?: Record<string, any>) => Promise<PendingAction | void>;
  onReject: (actionId: string) => Promise<void>;
  onEditPlaceholder: () => void;
  onEnableSend?: () => void;
}

export const ConfirmCard = ({ action, user, onApprove, onReject, onEditPlaceholder, onEnableSend }: ConfirmCardProps) => {
  const [loading, setLoading] = useState(false);
  const [currentStatus, setCurrentStatus] = useState(action.status);
  const [currentPreview, setCurrentPreview] = useState<Record<string, any>>(action.preview || {});
  const [failReason, setFailReason] = useState<string>(action.result?.message || '');
  const [timeLeft, setTimeLeft] = useState('');
  const [openDialog, setOpenDialog] = useState<'none' | 'email' | 'sheet' | 'event' | 'cells'>('none');
  const [isEdited, setIsEdited] = useState(Boolean(action.edited_args));

  const [displayedEmail, setDisplayedEmail] = useState({
    to: action.edited_args?.to || action.preview?.to || action.original_args?.to || '',
    cc: action.edited_args?.cc || action.preview?.cc || action.original_args?.cc || '',
    subject: action.edited_args?.subject || action.preview?.subject || action.original_args?.subject || '',
    body: action.edited_args?.body || action.preview?.body || action.original_args?.body || '',
  });
  const [displayedSheet, setDisplayedSheet] = useState({
    sheet_name: action.edited_args?.sheet_name || action.preview?.sheet_name || action.original_args?.sheet_name || '',
    count: action.edited_args?.count ?? action.preview?.target_count ?? action.original_args?.count ?? 0,
  });
  const [displayedEvent, setDisplayedEvent] = useState({
    title: action.edited_args?.title || action.preview?.event_title || action.original_args?.title || '',
    start_time: action.edited_args?.start_time || action.preview?.start_time || action.original_args?.start_time || '',
    end_time: action.edited_args?.end_time || action.preview?.end_time || action.original_args?.end_time || '',
    attendees: action.edited_args?.attendees || action.preview?.attendees || action.original_args?.attendees || [],
  });
  const [displayedCells, setDisplayedCells] = useState({
    sheet_name: action.edited_args?.sheet_name || action.preview?.sheet_name || action.original_args?.sheet_name || '',
    range_name: action.edited_args?.range_name || action.preview?.range_name || action.original_args?.range_name || '',
    values: action.edited_args?.values || action.preview?.values || action.original_args?.values || [],
  });

  // Đồng bộ khi prop action thay đổi (ví dụ duyệt từ tab Cần xác nhận)
  useEffect(() => {
    setCurrentStatus(action.status);
    setCurrentPreview(action.preview || {});
    setIsEdited(Boolean(action.edited_args));
    if (action.result?.message) setFailReason(action.result.message);
  }, [action.status, action.preview, action.edited_args, action.result]);

  useEffect(() => {
    if (currentStatus !== 'PENDING') return;
    const calculateTime = () => {
      const diff = Math.max(0, new Date(action.expires_at).getTime() - Date.now());
      if (diff === 0) {
        setCurrentStatus('EXPIRED');
        setTimeLeft('00:00');
        return;
      }
      const mins = Math.floor(diff / 60000);
      const secs = Math.floor((diff % 60000) / 1000);
      setTimeLeft(`${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`);
    };
    calculateTime();
    const timer = setInterval(calculateTime, 1000);
    return () => clearInterval(timer);
  }, [action.expires_at, currentStatus]);

  const applyApproveResult = (updated?: PendingAction | void) => {
    if (updated?.preview) setCurrentPreview(updated.preview);
    setCurrentStatus(updated?.status || 'APPROVED');
  };

  const handleApproveError = (err: any) => {
    if (err?.status !== 422 && err?.message !== '401_UNAUTHORIZED') {
      setCurrentStatus('FAILED');
      setFailReason(err?.message || 'Thực thi thất bại.');
    }
  };

  const handleAction = async (type: 'approve' | 'reject') => {
    if (loading || currentStatus !== 'PENDING') return;
    setLoading(true);
    try {
      if (type === 'approve') applyApproveResult(await onApprove(action.id));
      else { await onReject(action.id); setCurrentStatus('REJECTED'); }
    } catch (err: any) {
      if (type === 'approve') handleApproveError(err);
    } finally { setLoading(false); }
  };

  const approveEdited = async <T extends Record<string, any>>(args: T, onSuccess: (a: T) => void) => {
    try {
      const updated = await onApprove(action.id, args);
      onSuccess(args);
      setIsEdited(true);
      applyApproveResult(updated);
    } catch (err: any) {
      handleApproveError(err);
      throw err;
    }
  };

  const onEdit = () => {
    if (action.tool_name === 'send_email') setOpenDialog('email');
    else if (action.tool_name === 'delete_rows') setOpenDialog('sheet');
    else if (action.tool_name === 'create_event') setOpenDialog('event');
    else if (action.tool_name === 'update_cells') setOpenDialog('cells');
    else onEditPlaceholder();
  };

  const statusLabel = currentStatus === 'APPROVED'
    ? (action.tool_name === 'send_email' ? 'Đã gửi' : 'Đã duyệt')
    : currentStatus === 'FAILED' ? 'Thất bại'
    : currentStatus === 'REJECTED' ? 'Đã hủy'
    : currentStatus === 'EXPIRED' ? 'Đã hết hạn' : 'Chờ duyệt';

  return (
    <div style={{ marginTop: '12px', backgroundColor: 'var(--md-surface)', border: '1px solid var(--md-outline)', borderRadius: 'var(--radius-lg)', boxShadow: 'var(--elevation-2)', overflow: 'hidden', maxWidth: '680px', width: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px 16px', backgroundColor: 'var(--md-surface-container)', borderBottom: '1px solid var(--md-outline-variant)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span className="material-symbols-outlined" style={{ color: 'var(--md-warning)' }}>notification_important</span>
          <span style={{ fontWeight: 600, fontSize: '14px', color: 'var(--md-on-surface)' }}>CẦN XÁC NHẬN HÀNH ĐỘNG</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          {currentStatus === 'PENDING' && (
            <span style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', display: 'flex', alignItems: 'center', gap: '4px' }}>
              <span className="material-symbols-outlined" style={{ fontSize: '16px' }}>timer</span> {timeLeft}
            </span>
          )}
          {isEdited && (
            <span style={{ fontSize: '11px', fontWeight: 600, padding: '2px 8px', borderRadius: 'var(--radius-full)', backgroundColor: 'var(--md-primary-container)', color: 'var(--md-on-primary-container)' }}>
              Đã chỉnh sửa
            </span>
          )}
          <span style={{
            fontSize: '11px', fontWeight: 700, padding: '2px 8px', borderRadius: 'var(--radius-full)',
            backgroundColor: currentStatus === 'APPROVED' ? 'var(--md-success-container)' : currentStatus === 'FAILED' ? 'var(--md-error-container)' : currentStatus === 'REJECTED' ? 'var(--md-surface-container-highest)' : 'var(--md-warning-container)',
            color: currentStatus === 'APPROVED' ? 'var(--md-on-success-container)' : currentStatus === 'FAILED' ? 'var(--md-on-error-container)' : currentStatus === 'REJECTED' ? 'var(--md-on-surface-variant)' : 'var(--md-on-warning-container)',
          }}>
            {statusLabel}
          </span>
        </div>
      </div>

      <div style={{ padding: '16px' }}>
        <ActionPreviewContent
          toolName={action.tool_name}
          preview={currentPreview}
          currentStatus={currentStatus}
          user={user}
          isEdited={isEdited}
          displayedEmail={displayedEmail}
          displayedSheet={displayedSheet}
          displayedEvent={displayedEvent}
          displayedCells={displayedCells}
          onEnableSend={onEnableSend}
        />
      </div>

      {currentStatus === 'PENDING' ? (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: '8px', padding: '12px 16px', backgroundColor: 'var(--md-surface-container-low)', borderTop: '1px solid var(--md-outline-variant)' }}>
          <button onClick={() => handleAction('reject')} disabled={loading} style={{ color: 'var(--md-on-surface-variant)', padding: '8px 16px', borderRadius: 'var(--radius-full)', fontWeight: 500, fontSize: '13px' }}>Hủy</button>
          <button onClick={onEdit} disabled={loading} style={{ border: '1px solid var(--md-outline)', color: 'var(--md-primary)', padding: '8px 16px', borderRadius: 'var(--radius-full)', fontWeight: 500, fontSize: '13px' }}>Sửa</button>
          <button onClick={() => handleAction('approve')} disabled={loading} style={{ backgroundColor: 'var(--md-primary)', color: 'var(--md-on-primary)', padding: '8px 20px', borderRadius: 'var(--radius-full)', fontWeight: 500, fontSize: '13px', boxShadow: 'var(--elevation-1)' }}>
            {loading ? 'Đang duyệt...' : 'Duyệt'}
          </button>
        </div>
      ) : (
        <div style={{ padding: '10px 16px', backgroundColor: 'var(--md-surface-container)', fontSize: '12px', color: currentStatus === 'FAILED' ? 'var(--md-error)' : 'var(--md-on-surface-variant)', fontStyle: 'italic', borderTop: '1px solid var(--md-outline-variant)' }}>
          {currentStatus === 'APPROVED' ? '✓ Đã duyệt và lưu vào audit log.' : currentStatus === 'FAILED' ? `✕ Thất bại: ${failReason || 'Không thể thực thi.'}` : currentStatus === 'REJECTED' ? '✕ Hành động đã bị hủy.' : '⏱ Đã quá thời hạn xác nhận.'}
        </div>
      )}

      {action.tool_name === 'send_email' && (
        <EditEmailDialog isOpen={openDialog === 'email'} initialData={displayedEmail} onClose={() => setOpenDialog('none')} onSaveAndApprove={(a) => approveEdited(a, (v) => setDisplayedEmail({ to: v.to, cc: v.cc || '', subject: v.subject, body: v.body }))} />
      )}
      {action.tool_name === 'delete_rows' && (
        <EditSheetDialog isOpen={openDialog === 'sheet'} initialData={displayedSheet} onClose={() => setOpenDialog('none')} onSaveAndApprove={(a) => approveEdited(a, setDisplayedSheet)} />
      )}
      {action.tool_name === 'create_event' && (
        <EditEventDialog isOpen={openDialog === 'event'} initialData={displayedEvent} onClose={() => setOpenDialog('none')} onSaveAndApprove={(a) => approveEdited(a, setDisplayedEvent)} />
      )}
      {action.tool_name === 'update_cells' && (
        <EditCellsDialog isOpen={openDialog === 'cells'} initialData={displayedCells} onClose={() => setOpenDialog('none')} onSaveAndApprove={(a) => approveEdited(a, setDisplayedCells)} />
      )}
    </div>
  );
};
