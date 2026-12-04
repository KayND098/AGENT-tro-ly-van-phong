import { User } from '../types';

interface WorkspaceSettingsCardProps {
  user: User | null;
  onConnectAllWorkspace: () => void;
  onEnableDrafts: () => void;
  onConnectCalendar: () => void;
  onConnectSheets: () => void;
  onConnectDrive: () => void;
}

export const WorkspaceSettingsCard = ({
  user,
  onConnectAllWorkspace,
  onEnableDrafts,
  onConnectCalendar,
  onConnectSheets,
  onConnectDrive,
}: WorkspaceSettingsCardProps) => {
  const isDemo = Boolean(user?.demo_mode);
  const ws = user?.workspace;
  const canReadGmail = Boolean(user?.gmail?.can_read || user?.gmail?.connected);
  const canSendGmail = Boolean(user?.gmail?.can_send);
  const canDraft = Boolean(user?.gmail?.can_draft || ws?.gmail_can_draft);
  const calendarConnected = Boolean(ws?.calendar_connected);
  const sheetsConnected = Boolean(ws?.sheets_connected);
  const driveConnected = Boolean(ws?.drive_connected);
  const providers = ws?.providers || { email: 'mock', calendar: 'mock', sheets: 'mock', drive: 'mock' };

  const services = [
    {
      key: 'gmail_read',
      icon: 'mail',
      title: 'Gmail — Đọc & tìm kiếm thư',
      scope: 'gmail.readonly',
      connected: canReadGmail,
      provider: providers.email,
      actionLabel: 'Kết nối tất cả',
      onAction: onConnectAllWorkspace,
    },
    {
      key: 'gmail_send',
      icon: 'send',
      title: 'Gmail — Gửi email (có thẻ xác nhận)',
      scope: 'gmail.send',
      connected: canSendGmail,
      provider: providers.email,
      actionLabel: 'Kết nối tất cả',
      onAction: onConnectAllWorkspace,
    },
    {
      key: 'drafts',
      icon: 'drafts',
      title: 'Gmail — Tạo thư nháp (Drafts)',
      scope: 'gmail.compose',
      connected: canDraft,
      provider: providers.email,
      actionLabel: 'Bật tạo thư nháp',
      onAction: onEnableDrafts,
    },
    {
      key: 'calendar',
      icon: 'calendar_month',
      title: 'Google Calendar',
      scope: 'calendar.events',
      connected: calendarConnected,
      provider: providers.calendar,
      actionLabel: 'Kết nối Calendar',
      onAction: onConnectCalendar,
    },
    {
      key: 'sheets',
      icon: 'table_chart',
      title: 'Google Sheets',
      scope: 'spreadsheets',
      connected: sheetsConnected,
      provider: providers.sheets,
      actionLabel: 'Kết nối Sheets',
      onAction: onConnectSheets,
    },
    {
      key: 'drive',
      icon: 'folder_shared',
      title: 'Google Drive (Tìm & đọc nội dung Docs / Sheets)',
      scope: 'drive.readonly',
      connected: driveConnected,
      provider: providers.drive || providers.sheets,
      actionLabel: 'Kết nối Drive',
      onAction: onConnectDrive,
    },
  ];

  return (
    <section
      aria-label="Tiện ích Google Workspace"
      style={{
        maxWidth: '640px',
        width: '100%',
        margin: '0 auto',
        backgroundColor: 'var(--md-surface)',
        border: '1px solid var(--md-outline-variant)',
        borderRadius: 'var(--radius-lg)',
        padding: '24px',
        boxShadow: 'var(--elevation-1)',
        opacity: isDemo ? 0.78 : 1,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px', marginBottom: '16px' }}>
        <div>
          <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 600, color: 'var(--md-on-surface)' }}>
            Google Workspace (Gmail, Calendar, Sheets, Drive)
          </h3>
          <p style={{ margin: '2px 0 0 0', fontSize: '13px', color: 'var(--md-on-surface-variant)' }}>
            Liên kết gộp 1 lần duy nhất cho toàn bộ tính năng văn phòng
          </p>
        </div>
        {!isDemo && !(user?.gmail?.can_read && user?.gmail?.can_send && canDraft && calendarConnected && sheetsConnected && driveConnected) && (
          <button
            type="button"
            onClick={onConnectAllWorkspace}
            style={{
              padding: '9px 16px',
              borderRadius: 'var(--radius-md)',
              border: 'none',
              backgroundColor: 'var(--md-primary)',
              color: 'var(--md-on-primary)',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
              boxShadow: 'var(--elevation-1)',
            }}
          >
            Kết nối tất cả (1 lần)
          </button>
        )}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {!isDemo && services.every((s) => s.connected) ? (
          <div
            style={{
              padding: '12px 16px',
              borderRadius: 'var(--radius-md)',
              backgroundColor: 'var(--md-success-container)',
              color: 'var(--md-on-success-container)',
              fontSize: '13.5px',
              fontWeight: 500,
            }}
          >
            ✓ Đã kết nối đầy đủ tất cả dịch vụ Google Workspace (Gmail, Calendar, Sheets, Drive).
          </div>
        ) : (
          (isDemo ? services : services.filter((s) => !s.connected)).map((svc) => (
          <div
            key={svc.key}
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '12px',
              padding: '12px 16px',
              borderRadius: 'var(--radius-md)',
              backgroundColor: 'var(--md-surface-container-low)',
              border: '1px solid var(--md-outline-variant)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: '14px', fontWeight: 600, color: 'var(--md-on-surface)' }}>{svc.title}</span>
                  <span style={{
                    fontSize: '10.5px',
                    fontWeight: 600,
                    padding: '1px 7px',
                    borderRadius: 'var(--radius-full)',
                    backgroundColor: svc.provider === 'google' && !isDemo ? 'var(--md-primary-container)' : 'var(--md-surface-container-highest)',
                    color: svc.provider === 'google' && !isDemo ? 'var(--md-on-primary-container)' : 'var(--md-on-surface-variant)',
                    textTransform: 'uppercase',
                  }}>
                    {isDemo ? 'Mock' : svc.provider}
                  </span>
                </div>
                <div style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', marginTop: '2px' }}>
                  {isDemo
                    ? 'Vô hiệu trong chế độ demo'
                    : `Chưa kết nối (${svc.scope})`}
                </div>
              </div>
            </div>

            {!isDemo && !svc.connected && (
              <button
                type="button"
                onClick={svc.onAction}
                aria-label={svc.actionLabel}
                style={{
                  padding: '7px 14px',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--md-primary)',
                  backgroundColor: 'transparent',
                  color: 'var(--md-primary)',
                  fontSize: '12.5px',
                  fontWeight: 500,
                  cursor: 'pointer',
                }}
              >
                {svc.actionLabel}
              </button>
            )}
          </div>
        ))
        )}
      </div>

      <p style={{ margin: '14px 0 0 0', fontSize: '12.5px', lineHeight: 1.5, color: 'var(--md-on-surface-variant)' }}>
        Các thao tác tạo sự kiện lịch, cập nhật ô và xóa dòng bảng tính luôn bắt buộc tạo thẻ xác nhận trước khi thực thi.
      </p>
    </section>
  );
};
