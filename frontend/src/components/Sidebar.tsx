import { useEffect } from 'react';
import { ConversationSummary, TabType } from '../types';
import { ConversationList } from './ConversationList';
import { AppIcon, IconName } from './AppIcon';

interface SidebarProps {
  isOpen: boolean;
  isMobile: boolean;
  onCloseMobile: () => void;
  activeTab: TabType;
  onSelectTab: (tab: TabType) => void;
  onNewChat: () => void;
  pendingCount: number;
  conversations: ConversationSummary[];
  activeConversationId: string | null;
  onSelectConversation: (id: string) => void;
  onRenameConversation: (id: string, title: string) => Promise<void>;
  onDeleteConversation: (id: string) => Promise<void>;
}

export const Sidebar = ({
  isOpen,
  isMobile,
  onCloseMobile,
  activeTab,
  onSelectTab,
  onNewChat,
  pendingCount,
  conversations,
  activeConversationId,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
}: SidebarProps) => {
  // Đóng drawer khi nhấn phím Esc
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isMobile && isOpen) {
        onCloseMobile();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isMobile, isOpen, onCloseMobile]);

  const navItems: { id: TabType; label: string; icon: IconName; badge?: number }[] = [
    { id: 'chat', label: 'Trò chuyện', icon: 'chat' },
    { id: 'pending', label: 'Cần xác nhận', icon: 'bell', badge: pendingCount },
    { id: 'documents', label: 'Tài liệu nội bộ', icon: 'folder' },
    { id: 'audit', label: 'Nhật ký hoạt động', icon: 'history' },
    { id: 'settings', label: 'Cài đặt', icon: 'settings' },
  ];

  const sidebarContent = (
    <aside style={{
      width: isOpen ? '260px' : '72px',
      height: '100%',
      backgroundColor: 'var(--md-surface)',
      borderRight: '1px solid var(--md-outline-variant)',
      display: 'flex',
      flexDirection: 'column',
      padding: '12px',
      gap: '8px',
      transition: 'width var(--transition-normal)',
      overflowX: 'hidden',
    }}>
      {/* Nút '+ Cuộc trò chuyện mới' tối giản kiểu doanh nghiệp */}
      <button
        onClick={onNewChat}
        aria-label="Tạo cuộc trò chuyện mới"
        style={{
          height: '42px',
          borderRadius: 'var(--radius-md)',
          backgroundColor: 'var(--md-primary)',
          color: 'var(--md-on-primary)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: isOpen ? 'flex-start' : 'center',
          gap: '10px',
          padding: isOpen ? '0 14px' : '0',
          fontWeight: 600,
          fontSize: '13.5px',
          boxShadow: 'var(--elevation-1)',
          marginBottom: '6px',
          transition: 'all var(--transition-fast)',
        }}
        onMouseEnter={(e) => {
          e.currentTarget.style.opacity = '0.92';
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.opacity = '1';
        }}
      >
        <AppIcon name="plus" size={18} />
        {isOpen && <span>Cuộc trò chuyện mới</span>}
      </button>

      {/* Danh sách các mục điều hướng */}
      <nav style={{ display: 'flex', flexDirection: 'column', gap: '2px', flexShrink: 0 }}>
        {navItems.map((item) => {
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => {
                onSelectTab(item.id);
                if (isMobile) onCloseMobile();
              }}
              aria-label={item.label}
              style={{
                height: '40px',
                borderRadius: 'var(--radius-md)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: isOpen ? 'flex-start' : 'center',
                gap: '12px',
                padding: isOpen ? '0 12px' : '0',
                backgroundColor: isActive ? 'var(--md-primary-container)' : 'transparent',
                color: isActive ? 'var(--md-on-primary-container)' : 'var(--md-on-surface-variant)',
                fontWeight: isActive ? 600 : 500,
                fontSize: '13.5px',
                position: 'relative',
                transition: 'background var(--transition-fast)',
              }}
              onMouseEnter={(e) => {
                if (!isActive) e.currentTarget.style.backgroundColor = 'var(--md-surface-container-low)';
              }}
              onMouseLeave={(e) => {
                if (!isActive) e.currentTarget.style.backgroundColor = 'transparent';
              }}
            >
              <AppIcon name={item.icon} size={18} />
              {isOpen && <span style={{ flex: 1, textAlign: 'left', whiteSpace: 'nowrap' }}>{item.label}</span>}
              {/* Badge số lượng đang chờ */}
              {item.badge !== undefined && item.badge > 0 && (
                <span style={{
                  backgroundColor: 'var(--md-error)',
                  color: '#ffffff',
                  fontSize: '11px',
                  fontWeight: 700,
                  padding: '2px 7px',
                  borderRadius: 'var(--radius-full)',
                  marginLeft: isOpen ? 'auto' : '0',
                }}>
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Lịch sử cuộc trò chuyện bền vững */}
      {isOpen && (
        <ConversationList
          conversations={conversations}
          activeId={activeConversationId}
          onSelect={(id) => {
            onSelectConversation(id);
            if (isMobile) onCloseMobile();
          }}
          onRename={onRenameConversation}
          onDelete={onDeleteConversation}
        />
      )}
    </aside>
  );

  // Nếu là Mobile: Drawer có lớp Backdrop mờ
  if (isMobile) {
    if (!isOpen) return null;
    return (
      <div style={{
        position: 'fixed',
        inset: 0,
        zIndex: 100,
        display: 'flex',
      }}>
        {/* Backdrop */}
        <div
          onClick={onCloseMobile}
          style={{
            position: 'absolute',
            inset: 0,
            backgroundColor: 'rgba(0, 0, 0, 0.4)',
            backdropFilter: 'blur(2px)',
          }}
        />
        <div style={{ position: 'relative', zIndex: 101, height: '100%' }}>
          {sidebarContent}
        </div>
      </div>
    );
  }

  return sidebarContent;
};
