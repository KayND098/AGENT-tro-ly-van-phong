import { useRef, useEffect } from 'react';
import { ChatMessage, PendingAction, User } from '../types';
import { EmptyState } from './EmptyState';
import { ConfirmCard } from './ConfirmCard';
import { ChatInput } from './ChatInput';
import { ToolResultView } from './ToolResultView';

interface ChatViewProps {
  messages: ChatMessage[];
  loading: boolean;
  user?: User | null;
  searchQuery?: string;
  onSend: (text: string) => void;
  onApprove: (actionId: string, editedArgs?: Record<string, any>) => Promise<PendingAction | void>;
  onReject: (actionId: string) => Promise<void>;
  onEditPlaceholder: () => void;
  onConnectGmail?: () => void;
  onEnableSend?: () => void;
  onEnableDrafts?: () => void;
  onConnectCalendar?: () => void;
  onConnectSheets?: () => void;
}

export const ChatView = ({
  messages,
  loading,
  user,
  searchQuery = '',
  onSend,
  onApprove,
  onReject,
  onEditPlaceholder,
  onConnectGmail,
  onEnableSend,
  onEnableDrafts,
  onConnectCalendar,
  onConnectSheets,
}: ChatViewProps) => {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  const q = searchQuery.trim().toLowerCase();
  const visibleMessages = q
    ? messages.filter((m) =>
        m.content.toLowerCase().includes(q)
        || (m.tool_name || '').toLowerCase().includes(q)
        || JSON.stringify(m.result || '').toLowerCase().includes(q)
        || JSON.stringify(m.pending_action?.preview || '').toLowerCase().includes(q)
      )
    : messages;

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      height: '100%',
      position: 'relative',
      backgroundColor: 'var(--md-surface-container-low)',
    }}>
      <div style={{
        flex: 1,
        overflowY: 'auto',
        padding: '24px 16px',
        display: 'flex',
        flexDirection: 'column',
      }}>
        <div style={{ maxWidth: '800px', margin: '0 auto', width: '100%' }}>
          {messages.length === 0 ? (
            <EmptyState onSelectPrompt={onSend} />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
              {q && (
                <div style={{ fontSize: '12.5px', color: 'var(--md-on-surface-variant)', padding: '6px 12px', backgroundColor: 'var(--md-surface-container)', borderRadius: 'var(--radius-sm)' }}>
                  Đang lọc theo "{searchQuery.trim()}" — hiển thị {visibleMessages.length}/{messages.length} tin nhắn
                </div>
              )}

              {visibleMessages.length === 0 && q && (
                <div style={{ textAlign: 'center', padding: '32px 16px', color: 'var(--md-on-surface-variant)', fontSize: '14px' }}>
                  Không tìm thấy tin nhắn nào khớp với "{searchQuery.trim()}".
                </div>
              )}

              {visibleMessages.map((msg) => {
                const isUser = msg.role === 'user';
                return (
                  <div key={msg.id} style={{
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: isUser ? 'flex-end' : 'flex-start',
                    width: '100%',
                  }}>
                    <div style={{
                      maxWidth: '85%',
                      padding: '12px 18px',
                      borderRadius: isUser ? '20px 20px 4px 20px' : '20px 20px 20px 4px',
                      backgroundColor: isUser ? 'var(--md-surface-container-highest)' : 'var(--md-surface)',
                      color: 'var(--md-on-surface)',
                      border: isUser ? 'none' : '1px solid var(--md-outline-variant)',
                      boxShadow: isUser ? 'none' : 'var(--elevation-1)',
                      fontSize: '14.5px',
                      lineHeight: '1.5',
                      whiteSpace: 'pre-wrap',
                    }}>
                      {msg.content}
                    </div>

                    <ToolResultView
                      msg={msg}
                      onConnectGmail={onConnectGmail}
                      onConnectCalendar={onConnectCalendar}
                      onConnectSheets={onConnectSheets}
                      onEnableDrafts={onEnableDrafts}
                    />

                    {msg.pending_action && (
                      <ConfirmCard
                        action={msg.pending_action}
                        user={user}
                        onApprove={onApprove}
                        onReject={onReject}
                        onEditPlaceholder={onEditPlaceholder}
                        onEnableSend={onEnableSend}
                      />
                    )}

                    <span style={{ fontSize: '11px', color: 'var(--md-on-surface-variant)', marginTop: '4px', padding: '0 4px' }}>
                      {msg.timestamp}
                    </span>
                  </div>
                );
              })}

              {loading && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: 'var(--md-primary)', fontSize: '13px', padding: '12px 0' }}>
                  <span className="material-symbols-outlined" style={{ animation: 'spin 1.5s linear infinite' }}>
                    progress_activity
                  </span>
                  <span>Đang suy nghĩ và kiểm tra mức độ rủi ro...</span>
                </div>
              )}
              <div ref={scrollRef} />
            </div>
          )}
        </div>
      </div>

      <ChatInput onSend={onSend} disabled={loading} />
    </div>
  );
};
