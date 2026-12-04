import { PendingAction, User } from '../types';

interface ActionPreviewContentProps {
  toolName: string;
  preview: Record<string, any>;
  currentStatus: PendingAction['status'];
  user?: User | null;
  isEdited: boolean;
  displayedEmail: { to: string; cc: string; subject: string; body: string };
  displayedSheet: { sheet_name: string; count: number };
  displayedEvent: { title: string; start_time: string; end_time: string; attendees: string[] };
  displayedCells: { sheet_name: string; range_name: string; values: any[][] };
  onEnableSend?: () => void;
}

export const ActionPreviewContent = ({
  toolName,
  preview,
  currentStatus,
  user,
  isEdited,
  displayedEmail,
  displayedSheet,
  displayedEvent,
  displayedCells,
  onEnableSend,
}: ActionPreviewContentProps) => {
  const fromEmail = preview.from || user?.email || 'me@company.com';
  const disallowedList: string[] = Array.isArray(preview.disallowed_recipients) ? preview.disallowed_recipients : [];
  const isDisallowed = (rcptStr: string = '') => {
    const parts = rcptStr.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean);
    if (disallowedList.length > 0) return parts.some((p) => disallowedList.includes(p));
    const fromDomain = fromEmail.includes('@') ? fromEmail.split('@')[1].toLowerCase() : '';
    return parts.some((p) => fromDomain && !p.endsWith(`@${fromDomain}`));
  };
  const missingSendPermission = Boolean(user && !user.demo_mode && user.gmail && !user.gmail.can_send);

  if (toolName === 'send_email') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13.5px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <span style={{ color: 'var(--md-on-surface-variant)', width: '60px' }}>Từ:</span>
          <span>{fromEmail}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
          <span style={{ color: 'var(--md-on-surface-variant)', width: '60px' }}>Đến:</span>
          <strong>{displayedEmail.to}</strong>
          {isDisallowed(displayedEmail.to) && (
            <span style={{ backgroundColor: 'var(--md-warning-container)', color: 'var(--md-on-warning-container)', fontSize: '11px', padding: '1px 6px', borderRadius: 'var(--radius-sm)', fontWeight: 600 }}>
              Ngoài danh sách cho phép
            </span>
          )}
        </div>
        {displayedEmail.cc && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
            <span style={{ color: 'var(--md-on-surface-variant)', width: '60px' }}>Cc:</span>
            <span>{displayedEmail.cc}</span>
            {isDisallowed(displayedEmail.cc) && (
              <span style={{ backgroundColor: 'var(--md-warning-container)', color: 'var(--md-on-warning-container)', fontSize: '11px', padding: '1px 6px', borderRadius: 'var(--radius-sm)', fontWeight: 600 }}>
                Ngoài danh sách cho phép
              </span>
            )}
          </div>
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <span style={{ color: 'var(--md-on-surface-variant)', width: '60px' }}>Tiêu đề:</span>
          <span>{displayedEmail.subject}</span>
        </div>
        <div style={{ marginTop: '6px', padding: '10px 12px', backgroundColor: 'var(--md-surface-container)', borderRadius: 'var(--radius-sm)', borderLeft: '3px solid var(--md-primary)', whiteSpace: 'pre-wrap' }}>
          {displayedEmail.body}
        </div>
        {missingSendPermission && currentStatus === 'PENDING' && (
          <div style={{ marginTop: '6px', padding: '8px 12px', borderRadius: 'var(--radius-sm)', backgroundColor: 'var(--md-warning-container)', color: 'var(--md-on-warning-container)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap', fontSize: '12.5px' }}>
            <span>Bạn chưa cấp quyền gửi email.</span>
            {onEnableSend && (
              <button type="button" onClick={onEnableSend} style={{ padding: '4px 12px', borderRadius: 'var(--radius-full)', border: '1px solid currentColor', backgroundColor: 'transparent', color: 'inherit', fontSize: '12px', fontWeight: 600, cursor: 'pointer' }}>
                Cho phép gửi email
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  if (toolName === 'delete_rows') {
    const affectedText = preview.affected_range || (isEdited ? `Hàng 2 đến Hàng ${1 + Number(displayedSheet.count)}` : '');
    const sampleRows: any[][] = Array.isArray(preview.sample_rows_preview) ? preview.sample_rows_preview : [];
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13.5px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <div>Bảng tính: <strong>Sheet "{displayedSheet.sheet_name}"</strong></div>
          <span style={{ backgroundColor: 'var(--md-error-container)', color: 'var(--md-on-error-container)', fontSize: '11px', padding: '2px 8px', borderRadius: 'var(--radius-full)', fontWeight: 700 }}>
            Không thể hoàn tác
          </span>
        </div>
        <div>
          Số dòng ảnh hưởng:{' '}
          <strong style={{ color: 'var(--md-error)' }}>
            {affectedText} ({displayedSheet.count} dòng)
          </strong>
        </div>
        {sampleRows.length > 0 && (
          <div style={{ overflowX: 'auto', marginTop: '6px' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', border: '1px solid var(--md-outline-variant)' }}>
              <tbody>
                {sampleRows.map((row: any[], i: number) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--md-outline-variant)', backgroundColor: i % 2 === 0 ? 'var(--md-surface-container)' : 'transparent' }}>
                    <td style={{ padding: '6px 8px', color: 'var(--md-on-surface-variant)', width: '30px' }}>#{i + 1}</td>
                    {row.map((c, j) => <td key={j} style={{ padding: '6px 8px' }}>{String(c)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (toolName === 'create_event') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13.5px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span className="material-symbols-outlined" style={{ color: 'var(--md-primary)', fontSize: '18px' }}>event</span>
          <strong>{displayedEvent.title}</strong>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--md-on-surface-variant)' }}>
          <span className="material-symbols-outlined" style={{ fontSize: '16px' }}>schedule</span>
          <span>{displayedEvent.start_time} → {displayedEvent.end_time}</span>
        </div>
        {displayedEvent.attendees.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
            <span style={{ color: 'var(--md-on-surface-variant)', fontSize: '12.5px' }}>Người tham dự:</span>
            {displayedEvent.attendees.map((email, idx) => (
              <span key={idx} style={{ padding: '2px 8px', borderRadius: 'var(--radius-full)', backgroundColor: 'var(--md-surface-container)', border: '1px solid var(--md-outline-variant)', fontSize: '12px' }}>
                {email}
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (toolName === 'update_cells') {
    const rows = Array.isArray(displayedCells.values) ? displayedCells.values : [];
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13.5px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <div>Bảng tính: <strong>Sheet "{displayedCells.sheet_name}"</strong> — Vùng <code>{displayedCells.range_name}</code></div>
          <span style={{ backgroundColor: 'var(--md-warning-container)', color: 'var(--md-on-warning-container)', fontSize: '11px', padding: '2px 8px', borderRadius: 'var(--radius-full)', fontWeight: 700 }}>
            Ghi đè dữ liệu ({rows.length} dòng)
          </span>
        </div>
        {rows.length > 0 && (
          <div style={{ overflowX: 'auto', marginTop: '4px' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', border: '1px solid var(--md-outline-variant)' }}>
              <tbody>
                {rows.slice(0, 5).map((row, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--md-outline-variant)', backgroundColor: i % 2 === 0 ? 'var(--md-surface-container)' : 'transparent' }}>
                    <td style={{ padding: '6px 8px', color: 'var(--md-on-surface-variant)', width: '30px' }}>#{i + 1}</td>
                    {(Array.isArray(row) ? row : [row]).map((c, j) => <td key={j} style={{ padding: '6px 8px' }}>{String(c)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  return (
    <pre style={{ fontSize: '12px', backgroundColor: 'var(--md-surface-container)', padding: '10px', borderRadius: 'var(--radius-sm)', overflowX: 'auto' }}>
      {JSON.stringify(preview, null, 2)}
    </pre>
  );
};
