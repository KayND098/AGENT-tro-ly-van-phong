import { useState } from 'react';
import { ConversationSummary } from '../types';

interface ConversationListProps {
  conversations: ConversationSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onRename: (id: string, newTitle: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
}

const formatShortTime = (iso: string): string => {
  try {
    const diffSec = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
    if (diffSec < 60) return 'Vừa xong';
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)}p`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}g`;
    return new Date(iso).toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' });
  } catch {
    return '';
  }
};

export const ConversationList = ({
  conversations,
  activeId,
  onSelect,
  onRename,
  onDelete,
}: ConversationListProps) => {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const startEdit = (conv: ConversationSummary) => {
    setConfirmDeleteId(null);
    setEditingId(conv.id);
    setEditValue(conv.title);
  };

  const commitRename = async (id: string) => {
    const trimmed = editValue.trim();
    if (!trimmed) {
      setEditingId(null);
      return;
    }
    setBusyId(id);
    try {
      await onRename(id, trimmed);
      setEditingId(null);
    } finally {
      setBusyId(null);
    }
  };

  const commitDelete = async (id: string) => {
    setBusyId(id);
    try {
      await onDelete(id);
      setConfirmDeleteId(null);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0, marginTop: '8px', borderTop: '1px solid var(--md-outline-variant)', paddingTop: '10px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 10px 6px 10px', fontSize: '11.5px', fontWeight: 600, color: 'var(--md-on-surface-variant)', letterSpacing: '0.3px', textTransform: 'uppercase' }}>
        <span>Gần đây</span>
        <span>{conversations.length}</span>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '2px', paddingRight: '2px' }}>
        {conversations.length === 0 ? (
          <div style={{ padding: '12px 10px', fontSize: '12px', color: 'var(--md-on-surface-variant)', fontStyle: 'italic' }}>
            Chưa có cuộc trò chuyện nào
          </div>
        ) : conversations.map((conv) => {
          const isActive = conv.id === activeId;
          const isEditing = editingId === conv.id;
          const isConfirmDel = confirmDeleteId === conv.id;
          const isBusy = busyId === conv.id;

          if (isEditing) {
            return (
              <div key={conv.id} style={{ display: 'flex', alignItems: 'center', gap: '4px', padding: '4px 6px', borderRadius: 'var(--radius-md)', backgroundColor: 'var(--md-surface-container)' }}>
                <input
                  type="text"
                  value={editValue}
                  autoFocus
                  disabled={isBusy}
                  aria-label="Đổi tên cuộc trò chuyện"
                  onChange={(e) => setEditValue(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') commitRename(conv.id);
                    if (e.key === 'Escape') setEditingId(null);
                  }}
                  style={{ flex: 1, minWidth: 0, padding: '4px 6px', fontSize: '12.5px', border: '1px solid var(--md-primary)', borderRadius: 'var(--radius-xs)', backgroundColor: 'var(--md-surface)', color: 'var(--md-on-surface)' }}
                />
                <button type="button" disabled={isBusy} onClick={() => commitRename(conv.id)} aria-label="Lưu tên mới" style={{ color: 'var(--md-primary)', display: 'flex', padding: '2px' }}>
                  <span className="material-symbols-outlined" style={{ fontSize: '16px' }}>check</span>
                </button>
                <button type="button" disabled={isBusy} onClick={() => setEditingId(null)} aria-label="Hủy đổi tên" style={{ color: 'var(--md-on-surface-variant)', display: 'flex', padding: '2px' }}>
                  <span className="material-symbols-outlined" style={{ fontSize: '16px' }}>close</span>
                </button>
              </div>
            );
          }

          if (isConfirmDel) {
            return (
              <div key={conv.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '6px', padding: '6px 10px', borderRadius: 'var(--radius-md)', backgroundColor: 'var(--md-error-container)', color: 'var(--md-on-error-container)', fontSize: '12px' }}>
                <span style={{ fontWeight: 500 }}>Xóa hội thoại này?</span>
                <div style={{ display: 'flex', gap: '4px' }}>
                  <button type="button" disabled={isBusy} onClick={() => commitDelete(conv.id)} aria-label="Xác nhận xóa" style={{ color: 'var(--md-error)', fontWeight: 700, padding: '2px 6px', borderRadius: 'var(--radius-xs)' }}>Xóa</button>
                  <button type="button" disabled={isBusy} onClick={() => setConfirmDeleteId(null)} aria-label="Hủy xóa" style={{ color: 'inherit', padding: '2px 6px' }}>Hủy</button>
                </div>
              </div>
            );
          }

          return (
            <div
              key={conv.id}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                padding: '6px 8px 6px 10px',
                borderRadius: 'var(--radius-md)',
                backgroundColor: isActive ? 'var(--md-surface-container-highest)' : 'transparent',
                color: isActive ? 'var(--md-on-surface)' : 'var(--md-on-surface-variant)',
                transition: 'background var(--transition-fast)',
              }}
              onMouseEnter={(e) => { if (!isActive) e.currentTarget.style.backgroundColor = 'var(--md-surface-container-high)'; }}
              onMouseLeave={(e) => { if (!isActive) e.currentTarget.style.backgroundColor = 'transparent'; }}
            >
              <button
                type="button"
                onClick={() => onSelect(conv.id)}
                title={`${conv.title} (${formatShortTime(conv.updated_at)})`}
                style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '8px', textAlign: 'left', color: 'inherit', fontSize: '13px', fontWeight: isActive ? 600 : 400 }}
              >
                <span className="material-symbols-outlined" style={{ fontSize: '16px', flexShrink: 0, color: isActive ? 'var(--md-primary)' : 'var(--md-on-surface-variant)' }}>
                  chat_bubble_outline
                </span>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>
                  {conv.title}
                </span>
              </button>

              <button
                type="button"
                onClick={() => startEdit(conv)}
                aria-label={`Đổi tên ${conv.title}`}
                title="Đổi tên"
                style={{ color: 'var(--md-on-surface-variant)', display: 'flex', padding: '2px', borderRadius: 'var(--radius-xs)', opacity: 0.75 }}
              >
                <span className="material-symbols-outlined" style={{ fontSize: '15px' }}>edit</span>
              </button>
              <button
                type="button"
                onClick={() => { setEditingId(null); setConfirmDeleteId(conv.id); }}
                aria-label={`Xóa ${conv.title}`}
                title="Xóa"
                style={{ color: 'var(--md-on-surface-variant)', display: 'flex', padding: '2px', borderRadius: 'var(--radius-xs)', opacity: 0.75 }}
              >
                <span className="material-symbols-outlined" style={{ fontSize: '15px' }}>delete</span>
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
