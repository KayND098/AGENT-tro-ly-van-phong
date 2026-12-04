import { ChatMessage } from '../types';

interface ToolResultViewProps {
  msg: ChatMessage;
  onConnectGmail?: () => void;
  onConnectCalendar?: () => void;
  onConnectSheets?: () => void;
  onEnableDrafts?: () => void;
}

export const ToolResultView = ({
  msg,
  onConnectGmail,
  onConnectCalendar,
  onConnectSheets,
  onEnableDrafts,
}: ToolResultViewProps) => {
  if (!msg.result) return null;

  const connectMap: Record<string, { icon: string; fallback: string; btn: string; handler?: () => void }> = {
    gmail_not_connected: {
      icon: 'mail',
      fallback: 'Tài khoản này chưa kết nối Gmail.',
      btn: 'Kết nối Gmail',
      handler: onConnectGmail,
    },
    gmail_draft_scope_missing: {
      icon: 'drafts',
      fallback: 'Bạn chưa cấp quyền tạo thư nháp Gmail.',
      btn: 'Bật tạo thư nháp',
      handler: onEnableDrafts,
    },
    calendar_not_connected: {
      icon: 'calendar_month',
      fallback: 'Tài khoản này chưa kết nối Google Calendar.',
      btn: 'Kết nối Calendar',
      handler: onConnectCalendar,
    },
    sheets_not_connected: {
      icon: 'table_chart',
      fallback: 'Tài khoản này chưa kết nối Google Sheets.',
      btn: 'Kết nối Sheets',
      handler: onConnectSheets,
    },
  };

  const connectSpec = typeof msg.result?.error === 'string' ? connectMap[msg.result.error] : undefined;
  if (connectSpec) {
    return (
      <div style={{
        marginTop: '8px', display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap',
        padding: '10px 14px', backgroundColor: 'var(--md-surface-container)',
        border: '1px solid var(--md-outline-variant)', borderRadius: 'var(--radius-md)',
        fontSize: '13px', color: 'var(--md-on-surface-variant)',
      }}>
        <span className="material-symbols-outlined" style={{ fontSize: '18px', color: 'var(--md-primary)' }}>{connectSpec.icon}</span>
        <span style={{ flex: 1 }}>{msg.result.message || connectSpec.fallback}</span>
        {connectSpec.handler && (
          <button
            type="button"
            onClick={connectSpec.handler}
            aria-label={connectSpec.btn}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '6px 14px',
              borderRadius: 'var(--radius-full)', border: '1px solid var(--md-primary)',
              backgroundColor: 'transparent', color: 'var(--md-primary)',
              fontSize: '13px', fontWeight: 500, cursor: 'pointer',
            }}
          >
            <span className="material-symbols-outlined" style={{ fontSize: '15px' }}>link</span>
            {connectSpec.btn}
          </button>
        )}
      </div>
    );
  }

  if (msg.result?.error === 'spreadsheet_id_missing' || msg.result?.error === 'sheets_read_failed') {
    return (
      <div style={{ marginTop: '8px', padding: '10px 14px', borderRadius: 'var(--radius-md)', backgroundColor: 'var(--md-warning-container)', color: 'var(--md-on-warning-container)', fontSize: '13px' }}>
        {msg.result.message || msg.result.error}
      </div>
    );
  }

  if (msg.tool_name === 'search_email') {
    if (msg.result.error) {
      return (
        <div style={{ marginTop: '8px', padding: '10px 14px', borderRadius: 'var(--radius-md)', backgroundColor: 'var(--md-error-container)', color: 'var(--md-on-error-container)', fontSize: '13px' }}>
          {msg.result.message || msg.result.error}
        </div>
      );
    }
    const emails: any[] = msg.result.emails || [];
    return (
      <div style={{ marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '8px', width: '100%', maxWidth: '680px' }}>
        <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--md-on-surface-variant)' }}>
          Kết quả tìm thấy ({emails.length} email):
        </div>
        {emails.length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--md-on-surface-variant)', fontStyle: 'italic' }}>
            Không tìm thấy email phù hợp.
          </div>
        ) : emails.map((e: any) => (
          <div key={e.id} style={{
            backgroundColor: 'var(--md-surface)', border: '1px solid var(--md-outline-variant)',
            borderRadius: 'var(--radius-md)', padding: '12px', fontSize: '13px', boxShadow: 'var(--elevation-1)',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', marginBottom: '4px' }}>
              <strong>{e.from}</strong>
              <span style={{ fontSize: '11px', color: 'var(--md-on-surface-variant)' }}>{e.date}</span>
            </div>
            <div style={{ fontWeight: 500, color: 'var(--md-primary)', marginBottom: '2px' }}>{e.subject}</div>
            <div style={{ color: 'var(--md-on-surface-variant)', fontSize: '12px' }}>{e.body}</div>
          </div>
        ))}
      </div>
    );
  }

  if (msg.tool_name === 'list_events' && Array.isArray(msg.result.events)) {
    const events: any[] = msg.result.events;
    return (
      <div style={{ marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '8px', width: '100%', maxWidth: '680px' }}>
        <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--md-on-surface-variant)' }}>
          Lịch họp sắp tới ({events.length}):
        </div>
        {events.length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--md-on-surface-variant)', fontStyle: 'italic' }}>
            Không có sự kiện nào phù hợp.
          </div>
        ) : events.map((evt: any) => (
          <div key={evt.id} style={{
            backgroundColor: 'var(--md-surface)', border: '1px solid var(--md-outline-variant)',
            borderRadius: 'var(--radius-md)', padding: '10px 14px', fontSize: '13px', boxShadow: 'var(--elevation-1)',
          }}>
            <div style={{ fontWeight: 600 }}>📅 {evt.title}</div>
            <div style={{ fontSize: '12px', color: 'var(--md-on-surface-variant)', marginTop: '2px' }}>
              {evt.start_time} - {evt.end_time}
            </div>
            {Array.isArray(evt.attendees) && evt.attendees.length > 0 && (
              <div style={{ fontSize: '11.5px', color: 'var(--md-on-surface-variant)', marginTop: '4px' }}>
                Tham dự: {evt.attendees.join(', ')}
              </div>
            )}
          </div>
        ))}
      </div>
    );
  }

  if (msg.tool_name === 'search_documents' && Array.isArray(msg.result.documents)) {
    const docs: any[] = msg.result.documents;
    return (
      <div style={{ marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '8px', width: '100%', maxWidth: '680px' }}>
        <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--md-on-surface-variant)' }}>
          Tài liệu nội bộ phù hợp ({docs.length} trích đoạn):
        </div>
        {docs.length === 0 ? (
          <div style={{ fontSize: '13px', color: 'var(--md-on-surface-variant)', fontStyle: 'italic' }}>
            Không tìm thấy thông tin phù hợp trong kho tài liệu nội bộ.
          </div>
        ) : docs.map((doc: any, idx: number) => (
          <div key={`${doc.filename}-${idx}`} style={{
            backgroundColor: 'var(--md-surface)', border: '1px solid var(--md-outline-variant)',
            borderRadius: 'var(--radius-md)', padding: '12px 14px', fontSize: '13px', boxShadow: 'var(--elevation-1)',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', marginBottom: '6px', flexWrap: 'wrap' }}>
              <span style={{ fontWeight: 600, color: 'var(--md-primary)' }}>{doc.section || 'Nội dung chung'}</span>
              <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: 'var(--radius-full)', backgroundColor: 'var(--md-surface-container)', color: 'var(--md-on-surface-variant)' }}>
                📄 {doc.filename}
              </span>
            </div>
            <div style={{ color: 'var(--md-on-surface)', fontSize: '12.5px', lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>
              {doc.content}
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (msg.tool_name === 'read_range' && Array.isArray(msg.result.values)) {
    const rows: any[][] = msg.result.values;
    return (
      <div style={{ marginTop: '8px', width: '100%', maxWidth: '680px', backgroundColor: 'var(--md-surface)', border: '1px solid var(--md-outline-variant)', borderRadius: 'var(--radius-md)', padding: '12px', boxShadow: 'var(--elevation-1)' }}>
        <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '8px', color: 'var(--md-on-surface)' }}>
          Sheet "{msg.result.sheet_name}" ({msg.result.range}) — {Math.max(0, rows.length - 1)} dòng dữ liệu
        </div>
        {rows.length === 0 ? (
          <div style={{ fontSize: '12.5px', color: 'var(--md-on-surface-variant)', fontStyle: 'italic' }}>Không có dữ liệu.</div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', border: '1px solid var(--md-outline-variant)' }}>
              <tbody>
                {rows.slice(0, 12).map((row, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--md-outline-variant)', backgroundColor: i === 0 ? 'var(--md-surface-container)' : 'transparent', fontWeight: i === 0 ? 600 : 400 }}>
                    {row.map((cell, j) => <td key={j} style={{ padding: '6px 8px', whiteSpace: 'nowrap' }}>{String(cell)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (msg.tool_name === 'create_draft' && msg.result.draft_id) {
    return (
      <div style={{ marginTop: '8px', padding: '10px 14px', borderRadius: 'var(--radius-md)', backgroundColor: 'var(--md-success-container)', color: 'var(--md-on-success-container)', fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
        <span className="material-symbols-outlined" style={{ fontSize: '18px' }}>drafts</span>
        <span>{msg.result.message || 'Đã tạo thư nháp'} (Mã: <code>{msg.result.draft_id}</code>)</span>
      </div>
    );
  }

  return null;
};
